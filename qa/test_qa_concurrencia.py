"""QA · Concurrencia y carga: SQLite admite una sola escritura a la vez (RNF-07). Se busca que las
solicitudes simultáneas no fallen, que la bitácora no se bifurque y que un trabajo no se ejecute dos veces."""
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from conftest import API, csv_bytes


@pytest.fixture(scope="module")
def raw(app, admin, active_model):
    c = TestClient(app, raise_server_exceptions=False)
    c.headers.update(admin.headers)
    return c


def test_puntuaciones_en_paralelo(raw, sample_df):
    filas = sample_df.drop(columns="Class").head(40).to_dict(orient="records")
    with ThreadPoolExecutor(max_workers=8) as ex:
        codes = list(ex.map(lambda f: raw.post(f"{API}/score", json={"features": f}).status_code, filas))
    assert codes.count(200) == len(filas), f"códigos: {sorted(set(codes))}"
    assert raw.get(f"{API}/audit/verify").json()["valid"], "la cadena de la bitácora se bifurcó"


def test_lotes_y_puntuaciones_mezclados(raw, sample_df):
    lote = csv_bytes(sample_df.sample(3000, random_state=5)).getvalue()
    fila = sample_df.drop(columns="Class").iloc[3].to_dict()

    def tarea(i):
        if i % 4 == 0:
            return raw.post(f"{API}/score/batch", files={"file": ("l.csv", lote, "text/csv")}).status_code
        return raw.post(f"{API}/score", json={"features": fila}).status_code

    with ThreadPoolExecutor(max_workers=6) as ex:
        codes = list(ex.map(tarea, range(16)))
    assert all(c == 200 for c in codes), codes
    assert raw.get(f"{API}/audit/verify").json()["valid"]


def test_resolucion_simultanea_de_la_misma_alerta(raw, fraud_rows):
    aid = raw.post(f"{API}/score", json={"features": fraud_rows.iloc[1].to_dict()}).json()["alert_id"]
    assert aid
    estados = ["fraude_confirmado", "falso_positivo"] * 4
    with ThreadPoolExecutor(max_workers=8) as ex:
        codes = list(ex.map(lambda st: raw.post(f"{API}/alerts/{aid}/resolve", json={"status": st}).status_code, estados))
    assert all(c == 200 for c in codes), codes
    final = raw.get(f"{API}/alerts/{aid}").json()
    assert final["true_label"] == (1 if final["status"] == "fraude_confirmado" else 0), "etiqueta y estado no coinciden"
    assert raw.get(f"{API}/audit/verify").json()["valid"]


def test_un_trabajo_no_lo_toman_dos_workers(admin, dataset):
    from backend.app.db import SessionLocal
    from backend.app.models_db import TrainingJob
    from backend.app.worker import claim_job
    cfg = admin.post(f"{API}/model-configs", json={"name": "qa-carrera", "algorithm": "logistic_regression"}).json()
    job = admin.post(f"{API}/training-jobs", json={"dataset_id": dataset["id"], "config_id": cfg["id"]}).json()
    with ThreadPoolExecutor(max_workers=8) as ex:
        tomados = [r for r in ex.map(lambda _: claim_job(), range(8)) if r is not None]
    assert tomados == [job["id"]], f"el trabajo fue tomado {len(tomados)} veces"
    with SessionLocal() as s:  # se deja el trabajo como fallido para no afectar otras pruebas
        j = s.get(TrainingJob, job["id"])
        j.status, j.error = "failed", "cancelado por la prueba de QA"
        s.commit()


def test_microlote_maximo_de_10000_transacciones(raw, sample_df):
    import time
    filas = pd.concat([sample_df.drop(columns="Class")] * 2, ignore_index=True).head(10_000)
    t0 = time.perf_counter()
    r = raw.post(f"{API}/ingest/micro-batch", json={"transactions": filas.to_dict(orient="records")})
    dt = time.perf_counter() - t0
    assert r.status_code == 200, r.text[:300]
    assert r.json()["rows"] == 10_000
    assert dt < 120, f"10.000 transacciones tardaron {dt:.0f} s"
