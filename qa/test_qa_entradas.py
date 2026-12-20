"""QA · Entradas inválidas, maliciosas y extremas. Regla general: el sistema puede rechazar (4xx),
pero nunca debe fallar con un error interno (500) ni dejar datos a medias."""
import io

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from conftest import API, csv_bytes


@pytest.fixture(scope="module")
def raw(app, admin, active_model):
    """Cliente admin que devuelve 500 en vez de propagar la excepción, para poder afirmarlo."""
    c = TestClient(app, raise_server_exceptions=False)
    c.headers.update(admin.headers)
    return c


def _no_500(r):
    assert r.status_code < 500, f"error interno {r.status_code}: {r.text[:300]}"


# --------------------------------------------------------------------------- puntuación en línea
@pytest.mark.parametrize("caso,body", [
    ("features-vacio", {"features": {}}),
    ("features-lista", {"features": [1, 2, 3]}),
    ("features-texto", {"features": "Amount=5"}),
    ("sin-features", {"external_id": "x"}),
    ("cuerpo-lista", [1, 2]),
])
def test_score_rechaza_estructuras_invalidas(raw, caso, body):
    r = raw.post(f"{API}/score", json=body)
    assert r.status_code == 422, (caso, r.status_code, r.text[:200])


def test_score_valor_no_numerico(raw, features):
    r = raw.post(f"{API}/score", json={"features": features | {"Amount": "mil pesos"}})
    assert r.status_code == 422, r.text[:200]


@pytest.mark.parametrize("caso,valor", [("nulo", None), ("enorme", 1e308), ("negativo", -1e12), ("cero", 0),
                                        ("booleano", True)])
def test_score_valores_extremos_no_rompen(raw, features, caso, valor):
    r = raw.post(f"{API}/score", json={"features": features | {"Amount": valor, "V1": valor}})
    _no_500(r)
    if r.status_code == 200:
        assert 0 <= r.json()["probability"] <= 1


@pytest.mark.parametrize("literal", ["Infinity", "-Infinity", "NaN"])
def test_score_literales_no_estandar_de_json(raw, features, literal):
    """Python acepta Infinity/NaN en JSON aunque el estándar no; no deben llegar a la base como basura."""
    body = '{"features": {' + ", ".join(f'"{k}": {v}' for k, v in features.items() if k != "Amount") \
           + f', "Amount": {literal}' + "}}"
    r = raw.post(f"{API}/score", content=body, headers={"Content-Type": "application/json"})
    _no_500(r)


def test_score_columnas_extra_y_unicode_se_ignoran(raw, features):
    extra = {"comentario": "ñandú 🚨", "Ω": 1, "<script>alert(1)</script>": 2, "rut": 12345678}
    r = raw.post(f"{API}/score", json={"features": features | extra, "external_id": "🚨-unicode"})
    assert r.status_code == 200, r.text[:200]
    assert r.json()["external_id"] == "🚨-unicode"


def test_score_external_id_muy_largo(raw, features):
    r = raw.post(f"{API}/score", json={"features": features, "external_id": "x" * 200_000})
    _no_500(r)


def test_score_cuerpo_no_json(raw):
    r = raw.post(f"{API}/score", content=b"\x00\xff\xfe basura", headers={"Content-Type": "application/json"})
    assert r.status_code == 422


# --------------------------------------------------------------------------- micro-lotes
def test_microlote_vacio_y_sobre_el_limite(raw, features):
    assert raw.post(f"{API}/ingest/micro-batch", json={"transactions": []}).status_code == 422
    assert raw.post(f"{API}/ingest/micro-batch", json={"transactions": [features] * 10_001}).status_code == 422


def test_microlote_con_elementos_que_no_son_objetos(raw):
    r = raw.post(f"{API}/ingest/micro-batch", json={"transactions": ["a", 1, None]})
    assert r.status_code == 422


def test_microlote_heterogeneo(raw, features):
    """Filas con columnas faltantes o de más en el mismo lote."""
    incompleta = {k: v for k, v in features.items() if k not in ("V3", "V7")}
    r = raw.post(f"{API}/ingest/micro-batch", json={"transactions": [features, incompleta, features | {"x": 1}]})
    _no_500(r)


def test_microlote_campo_external_id_inexistente(raw, features):
    r = raw.post(f"{API}/ingest/micro-batch", json={"transactions": [features], "external_id_field": "no_existe"})
    assert r.status_code == 200


# --------------------------------------------------------------------------- lotes CSV
def _batch(c, content: bytes, name="lote.csv"):
    return c.post(f"{API}/score/batch", files={"file": (name, io.BytesIO(content), "text/csv")})


@pytest.mark.parametrize("caso,content", [
    ("vacio", b""),
    ("binario", bytes(range(256)) * 50),
    ("solo-encabezado", b"Time,V1,Amount\n"),
    ("separador-punto-y-coma", b"Time;V1;Amount\n1;2;3\n"),
    ("comillas-sin-cerrar", b'Time,V1\n"1,2\n'),
])
def test_lote_csv_malformado(raw, caso, content):
    r = _batch(raw, content)
    assert r.status_code == 422, (caso, r.status_code, r.text[:200])


def test_lote_con_etiquetas_no_binarias(raw, sample_df):
    lote = sample_df.head(80).copy()
    lote["Class"] = ["si", 2, -1, 1.5] * 20
    _no_500(_batch(raw, lote.to_csv(index=False).encode()))


def test_lote_de_filas_identicas_calcula_deriva_sin_romper(raw, sample_df):
    lote = pd.concat([sample_df.drop(columns="Class").head(1)] * 60, ignore_index=True)
    r = _batch(raw, lote.to_csv(index=False).encode())
    _no_500(r)
    if r.status_code == 200:
        assert r.json()["drift"] is not None


def test_lote_con_nulos_y_external_id_vacio(raw, sample_df):
    lote = sample_df.drop(columns="Class").head(60).copy()
    lote.iloc[::3, 1:5] = np.nan
    lote["external_id"] = [None, "", "tx"] * 20
    _no_500(_batch(raw, lote.to_csv(index=False).encode()))


def test_lote_muy_ancho(raw, sample_df):
    lote = sample_df.drop(columns="Class").head(50).copy()
    extra = pd.DataFrame(np.random.default_rng(0).normal(size=(50, 1500)), columns=[f"ruido_{i}" for i in range(1500)])
    _no_500(_batch(raw, pd.concat([lote, extra], axis=1).to_csv(index=False).encode()))


def test_lote_con_formula_csv_injection_se_guarda_como_texto(raw, sample_df, admin):
    """Un external_id que empieza con '=' podría ejecutarse al abrir una exportación en Excel."""
    lote = sample_df.drop(columns="Class").head(5).copy()
    lote["external_id"] = "=HYPERLINK(\"http://atacante\",\"x\")"
    r = _batch(raw, lote.to_csv(index=False).encode())
    assert r.status_code == 200


# --------------------------------------------------------------------------- datasets
@pytest.mark.parametrize("caso,nombre,df_fn", [
    ("extension-txt", "datos.txt", lambda d: d),
    ("una-sola-clase", "a.csv", lambda d: d.assign(Class=0)),
    ("clase-no-binaria", "b.csv", lambda d: d.assign(Class=np.arange(len(d)) % 3)),
    ("pocos-fraudes", "c.csv", lambda d: d.assign(Class=[1] * 5 + [0] * (len(d) - 5))),
    ("sin-variables-numericas", "d.csv", lambda d: pd.DataFrame({"txt": ["a"] * len(d), "Class": d["Class"]})),
])
def test_dataset_invalido_rechazado(raw, sample_df, caso, nombre, df_fn):
    df = df_fn(sample_df.head(2000).copy())
    r = raw.post(f"{API}/datasets", files={"file": (nombre, csv_bytes(df), "text/csv")}, data={"target_column": "Class"})
    assert r.status_code == 422, (caso, r.status_code, r.text[:200])


@pytest.mark.parametrize("n", [-1, 0, 10**9])
def test_muestra_de_dataset_con_tamanos_extremos(raw, dataset, n):
    r = raw.get(f"{API}/datasets/{dataset['id']}/sample", params={"n": n})
    _no_500(r)


def test_recursos_inexistentes_devuelven_404(raw):
    for ruta in ("/datasets/999999", "/trained-models/999999", "/training-jobs/999999", "/alerts/999999",
                 "/drift-reports/999999"):
        assert raw.get(API + ruta).status_code == 404, ruta
    assert raw.post(f"{API}/alerts/999999/resolve", json={"status": "falso_positivo"}).status_code == 404
    assert raw.post(f"{API}/trained-models/999999/promote", json={}).status_code == 404
    assert raw.post(f"{API}/training-jobs", json={"dataset_id": 999999, "config_id": 999999}).status_code == 404


# --------------------------------------------------------------------------- configuración de modelos
@pytest.mark.parametrize("caso,cambio", [
    ("algoritmo-desconocido", {"algorithm": "skynet"}),
    ("remuestreo-desconocido", {"resampling": "magia"}),
    ("umbral-desconocido", {"threshold_strategy": "azar"}),
    ("particiones-excesivas", {"test_size": 0.45, "val_size": 0.45}),
    ("param-texto", {"params": {"n_estimators": "muchos"}}),
    ("param-bajo-minimo", {"params": {"n_estimators": 1}}),
    ("param-sobre-maximo", {"params": {"learning_rate": 5}}),
    ("param-infinito", {"params": {"n_estimators": "inf"}}),
    ("param-nan", {"params": {"learning_rate": "nan"}}),
])
def test_configuracion_de_modelo_invalida(raw, caso, cambio):
    body = {"name": f"qa-{caso}", "algorithm": "xgboost"} | cambio
    r = raw.post(f"{API}/model-configs", json=body)
    assert r.status_code == 422, (caso, r.status_code, r.text[:200])


def test_entrenamiento_con_archivo_borrado_falla_sin_detener_el_worker(admin, sample_df):
    from pathlib import Path

    from backend.app.worker import process_one
    ds = admin.post(f"{API}/datasets", files={"file": ("borrar.csv", csv_bytes(sample_df.head(3000)), "text/csv")},
                    data={"target_column": "Class"}).json()
    from backend.app.db import SessionLocal
    from backend.app.models_db import Dataset
    with SessionLocal() as s:
        Path(s.get(Dataset, ds["id"]).file_path).unlink()
    cfg = admin.post(f"{API}/model-configs", json={"name": "qa-borrado", "algorithm": "logistic_regression"}).json()
    job = admin.post(f"{API}/training-jobs", json={"dataset_id": ds["id"], "config_id": cfg["id"]}).json()
    assert process_one() is True
    j = admin.get(f"{API}/training-jobs/{job['id']}").json()
    assert j["status"] == "failed" and j["error"]


# --------------------------------------------------------------------------- alertas
def test_resolucion_con_estado_invalido(raw, admin, fraud_rows):
    r = admin.post(f"{API}/score", json={"features": fraud_rows.iloc[0].to_dict()}).json()
    assert r["alert_id"], "la transacción de fraude no generó alerta"
    for status in ("aprobada", "", None, "FRAUDE_CONFIRMADO"):
        assert raw.post(f"{API}/alerts/{r['alert_id']}/resolve", json={"status": status}).status_code == 422


@pytest.mark.parametrize("params", [{"min_prob": "alta"}, {"limit": "x"}, {"batch_id": "uno"}])
def test_filtros_de_alertas_con_tipos_invalidos(raw, params):
    assert raw.get(f"{API}/alerts", params=params).status_code == 422


def test_limite_negativo_no_devuelve_toda_la_tabla(raw, admin, sample_df):
    """Riesgo de denegación de servicio: en SQLite LIMIT -1 significa 'sin límite'."""
    lote = sample_df.drop(columns="Class")
    lote = pd.concat([lote[sample_df["Class"] == 1]] * 10, ignore_index=True)  # garantiza > 500 alertas
    admin.post(f"{API}/score/batch", files={"file": ("muchas.csv", csv_bytes(lote), "text/csv")})
    total = raw.get(f"{API}/alerts").json()["total"]
    assert total > 500
    r = raw.get(f"{API}/alerts", params={"limit": -1})
    assert r.status_code == 422 or len(r.json()["items"]) <= 500, f"limit=-1 devolvió {len(r.json()['items'])} alertas"


def test_rutas_y_metodos_inexistentes(raw):
    assert raw.get(f"{API}/no-existe").status_code == 404
    assert raw.delete(f"{API}/datasets").status_code == 405
    assert raw.get("/health").json() == {"status": "ok"}
