"""Análisis previo: detecta objetivo, fugas, identificadores, contadores de tiempo y recomienda modelos."""
import io

import numpy as np
import pandas as pd
import pytest

from fraudcore.precheck import analyze, detect_target


@pytest.fixture(scope="module")
def tricky_df(sample_df):
    df = sample_df.copy()
    rng = np.random.default_rng(0)
    df = df.sort_values("Time").reset_index(drop=True)
    df.insert(0, "TX_ID", np.arange(1, len(df) + 1))                       # identificador
    df["ACCOUNT_ID"] = rng.integers(1, 5000, len(df))                       # identificador de entidad
    df["ALERT_ID"] = np.where(df["Class"] == 1, rng.integers(1, 300, len(df)), -1)   # fuga de etiqueta
    df["STEP"] = np.arange(len(df)) // 100                                 # contador de tiempo
    df["COUNTRY"] = "CL"                                                   # constante
    df = df.rename(columns={"Class": "IS_FRAUD"})
    df["IS_FRAUD"] = df["IS_FRAUD"].astype(bool)
    return df


def test_detects_target(tricky_df):
    assert detect_target(tricky_df)[0]["column"] == "IS_FRAUD"


def test_flags_leak_ids_time_and_constants(tricky_df):
    r = analyze(tricky_df, benchmark=False)
    kinds = {(f["column"], f["kind"]) for f in r["findings"]}
    assert ("ALERT_ID", "fuga") in kinds and r["verdict"] == "no apto"
    assert ("TX_ID", "identificador") in kinds and ("ACCOUNT_ID", "identificador") in kinds
    assert ("STEP", "tiempo") in kinds
    assert ("COUNTRY", "constante") in kinds
    assert {"ALERT_ID", "TX_ID", "ACCOUNT_ID"} <= set(r["drop_columns"])
    assert "V14" in r["usable_features"] and "ALERT_ID" not in r["usable_features"]


def test_clean_dataset_recommends_models(sample_df):
    r = analyze(sample_df, benchmark=True)
    assert r["verdict"] in ("apto", "apto con advertencias")
    assert r["target"] == "Class"
    rec = r["recommendations"]
    assert rec["train_now"] and rec["models"][0]["algorithm"] == "xgboost"
    assert rec["models"][0]["role"] == "Candidato a producción"
    assert len(r["benchmark"]["models"]) >= 2


def test_no_signal_is_reported():
    rng = np.random.default_rng(1)
    df = pd.DataFrame({"x1": rng.normal(size=3000), "x2": rng.normal(size=3000),
                       "y": (rng.random(3000) < 0.1).astype(int)})
    r = analyze(df, target="y", benchmark=True)
    assert any(f["kind"] == "sin señal" for f in r["findings"])
    assert not r["recommendations"]["train_now"]


def test_api_analyze_and_create_clean_dataset(client, tricky_df):
    csv = io.BytesIO(tricky_df.to_csv(index=False).encode())
    r = client.post("/api/v1/datasets/analyze", files={"file": ("tricky.csv", csv, "text/csv")},
                    data={"benchmark": "false"})
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["verdict"] == "no apto" and "ALERT_ID" in rep["drop_columns"]
    assert client.get(f"/api/v1/datasets/analysis/{rep['token']}").status_code == 200
    r = client.post("/api/v1/datasets/from-analysis", json={"token": rep["token"], "target_column": "IS_FRAUD",
                                                           "drop_columns": rep["drop_columns"]})
    assert r.status_code == 201, r.text
    cols = r.json()["profile"]["columns"]
    assert "ALERT_ID" not in cols and "TX_ID" not in cols and "IS_FRAUD" in cols
    # el análisis temporal se elimina tras usarlo
    assert client.get(f"/api/v1/datasets/analysis/{rep['token']}").status_code == 404
