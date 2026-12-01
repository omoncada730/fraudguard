"""Prueba de extremo a extremo de la API: ingesta → definición → entrenamiento → promoción →
puntuación → alerta → resolución → auditoría."""
import io

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DatabaseError

from backend.app.config import settings
from backend.app.db import engine
from backend.app.main import app
from backend.app.worker import process_one


def _csv(df):
    return io.BytesIO(df.to_csv(index=False).encode())


def test_auth_required():
    with TestClient(app) as c:
        assert c.get("/api/v1/datasets").status_code == 401


def test_full_flow(client, sample_df):
    # 1. Ingesta de dataset
    r = client.post("/api/v1/datasets", files={"file": ("train.csv", _csv(sample_df), "text/csv")},
                    data={"name": "sintético", "target_column": "Class"})
    assert r.status_code == 201, r.text
    ds = r.json()
    assert ds["n_fraud"] == int(sample_df["Class"].sum())

    # Dataset inválido
    bad = client.post("/api/v1/datasets", files={"file": ("x.csv", _csv(sample_df.drop(columns="Class")), "text/csv")})
    assert bad.status_code == 422

    # 2. Definición de modelo (core) y entrenamiento
    cat = client.get("/api/v1/models/catalog").json()
    assert "xgboost" in cat["models"]
    cfg = client.post("/api/v1/model-configs", json={"name": "xgb-test", "algorithm": "xgboost",
                                                     "params": {"n_estimators": 60}, "resampling": "smote"}).json()
    job = client.post("/api/v1/training-jobs", json={"dataset_id": ds["id"], "config_id": cfg["id"]}).json()
    assert job["status"] == "queued"
    assert process_one()
    job = client.get(f"/api/v1/training-jobs/{job['id']}").json()
    assert job["status"] == "done", job["log"]
    model = client.get(f"/api/v1/trained-models/{job['model_id']}").json()
    assert model["metrics"]["test"]["auc_pr"] > 0.5

    # 3. Promoción (RF-10)
    r = client.post(f"/api/v1/trained-models/{model['id']}/promote", json={"force": True, "reason": "prueba automatizada"})
    assert r.status_code == 200 and r.json()["is_active"]

    # 4. Puntuación en línea con explicación
    fraud_row = sample_df[sample_df["Class"] == 1].drop(columns="Class").iloc[0].to_dict()
    r = client.post("/api/v1/score", json={"external_id": "tx-1", "features": fraud_row})
    assert r.status_code == 200, r.text
    sc = r.json()
    assert 0 <= sc["probability"] <= 1 and len(sc["explanation"]) == 5

    # Esquema inválido
    assert client.post("/api/v1/score", json={"features": {"foo": 1}}).status_code == 422

    # 5. Lote con etiquetas → alertas + reporte de deriva y efectividad
    r = client.post("/api/v1/score/batch", files={"file": ("lote.csv", _csv(sample_df.sample(1000, random_state=1)), "text/csv")})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["drift"] is not None and b["drift"]["performance"] is not None
    assert b["alerts"] >= 1

    # Micro-lote JSON (OE1)
    mb = sample_df.drop(columns="Class").head(60).to_dict(orient="records")
    assert client.post("/api/v1/ingest/micro-batch", json={"transactions": mb}).status_code == 200

    # 6. Cola de alertas y resolución
    alerts = client.get("/api/v1/alerts", params={"status": "pendiente"}).json()
    assert alerts["total"] >= 1
    probs = [a["priority"] for a in alerts["items"]]
    assert probs == sorted(probs, reverse=True)
    aid = alerts["items"][0]["id"]
    r = client.post(f"/api/v1/alerts/{aid}/resolve", json={"status": "fraude_confirmado", "notes": "verificado"})
    assert r.status_code == 200 and r.json()["true_label"] == 1

    # 7. Indicadores, retroalimentación y auditoría
    ov = client.get("/api/v1/metrics/overview").json()
    assert ov["transactions_scored"] > 1000 and ov["latency_ms_p95"] is not None
    r = client.post(f"/api/v1/datasets/{ds['id']}/augment-with-feedback")
    assert r.status_code == 201 and r.json()["rows"] > ds["rows"]
    v = client.get("/api/v1/audit/verify").json()
    assert v["valid"] and v["entries_checked"] > 5


def test_batch_is_saved_in_chunks(client, sample_df, monkeypatch):
    """Un lote mayor que el bloque de inserción se guarda completo, en varias transacciones."""
    import backend.app.services as svc
    monkeypatch.setattr(svc, "INSERT_CHUNK", 300)
    lote = sample_df.sample(1000, random_state=7)
    r = client.post("/api/v1/score/batch", files={"file": ("lote.csv", _csv(lote), "text/csv")})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["rows"] == 1000
    alerts = client.get("/api/v1/alerts", params={"batch_id": b["batch_id"], "limit": 500}).json()
    assert alerts["total"] == b["alerts"]
    with engine.connect() as conn:
        n = conn.execute(text("SELECT COUNT(*) FROM transactions WHERE batch_id = :b"), {"b": b["batch_id"]}).scalar()
    assert n == 1000


def test_audit_log_is_immutable(client):
    with engine.begin() as conn:
        with pytest.raises(DatabaseError):
            conn.execute(text("UPDATE audit_log SET actor='x'"))
    with engine.begin() as conn:
        with pytest.raises(DatabaseError):
            conn.execute(text("DELETE FROM audit_log"))


def test_batch_alert_explained_on_demand(client, sample_df, monkeypatch):
    """OE4: las alertas de lote que quedan fuera del tope de explicaciones se explican al abrirlas,
    sin modificar la puntuación registrada (inmutable)."""
    from backend.app.config import settings as cfg
    monkeypatch.setattr(cfg, "MAX_BATCH_EXPLANATIONS", 0)
    lote = sample_df[sample_df["Class"] == 1].head(20)
    r = client.post("/api/v1/score/batch", files={"file": ("lote.csv", _csv(lote), "text/csv")})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["alerts"] >= 1
    item = client.get("/api/v1/alerts", params={"batch_id": b["batch_id"]}).json()["items"][0]
    assert item["top_feature"] is None  # aún sin explicación
    detail = client.get(f"/api/v1/alerts/{item['id']}").json()
    assert len(detail["explanation"]) == 5
    again = client.get(f"/api/v1/alerts/{item['id']}").json()
    assert again["explanation"] == detail["explanation"]  # se guarda y no se recalcula
    with engine.connect() as conn:
        sid = conn.execute(text("SELECT score_id FROM alerts WHERE id = :a"), {"a": item["id"]}).scalar()
        assert conn.execute(text("SELECT explanation FROM scores WHERE id = :s"), {"s": sid}).scalar() in (None, "null")
        n = conn.execute(text("SELECT COUNT(*) FROM audit_log WHERE action = 'explanation_computed' "
                              "AND entity_id = :s"), {"s": str(sid)}).scalar()
    assert n == 1
