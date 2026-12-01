import numpy as np
import pytest
from sklearn.metrics import average_precision_score, recall_score

from fraudcore.drift import compute_drift
from fraudcore.evaluation import compute_metrics
from fraudcore.registry import CATALOG, coerce_params
from fraudcore.schema import SchemaError, validate_training_frame
from fraudcore.scoring import Scorer
from fraudcore.training import TrainConfig, train


def test_schema_rejects_missing_target(sample_df):
    assert validate_training_frame(sample_df.drop(columns="Class"))
    with pytest.raises(SchemaError):
        train(sample_df.drop(columns="Class"), TrainConfig(algorithm="logistic_regression"))


@pytest.mark.parametrize("resampling", ["none", "smote", "undersample", "smote_under", "smote_tomek"])
def test_resampling_only_touches_train(sample_df, resampling):
    """El conjunto de prueba conserva tamaño y prevalencia real (sin fuga de datos)."""
    r = train(sample_df, TrainConfig(algorithm="logistic_regression", resampling=resampling, seed=1))
    sp = r["report"]["split"]
    n, n_fraud = len(sample_df), int(sample_df["Class"].sum())
    assert sp["test"] == pytest.approx(n * 0.2, abs=2)
    assert sp["test_fraud"] == pytest.approx(n_fraud * 0.2, abs=2)
    assert r["report"]["metrics"]["test"]["n"] == sp["test"]
    if resampling in ("smote", "smote_under", "smote_tomek"):
        assert sp["train_fraud_after_resampling"] > sp["train_fraud"]


def test_reproducible_with_seed(sample_df):
    a = train(sample_df, TrainConfig(algorithm="random_forest", params={"n_estimators": 30}, seed=5))
    b = train(sample_df, TrainConfig(algorithm="random_forest", params={"n_estimators": 30}, seed=5))
    assert a["report"]["metrics"]["test"] == b["report"]["metrics"]["test"]


def test_metrics_match_sklearn():
    rng = np.random.default_rng(0)
    y = (rng.random(1000) < 0.05).astype(int)
    p = np.clip(y * 0.6 + rng.random(1000) * 0.5, 0, 1)
    m = compute_metrics(y, p, 0.5)
    assert m["recall"] == pytest.approx(recall_score(y, p >= 0.5))
    assert m["auc_pr"] == pytest.approx(average_precision_score(y, p))


@pytest.mark.parametrize("alg", list(CATALOG))
def test_every_catalog_model_trains_and_explains(sample_df, alg):
    params = {"n_estimators": 30} if "n_estimators" in CATALOG[alg]["params"] else {}
    r = train(sample_df, TrainConfig(algorithm=alg, params=params, resampling="smote" if alg != "isolation_forest" else "none"))
    s = Scorer(r["artifact"])
    out = s.score(sample_df.drop(columns="Class").head(5), explain=True)
    assert len(out["proba"]) == 5 and all(0 <= p <= 1 for p in out["proba"])
    assert len(out["explanations"][0]) == 5


def test_coerce_params_validates():
    assert coerce_params("xgboost", {"max_depth": "3"})["max_depth"] == 3
    with pytest.raises(ValueError):
        coerce_params("xgboost", {"learning_rate": 5})


def test_drift_detects_shift(sample_df):
    import sys
    from make_sample import make
    r = train(sample_df, TrainConfig(algorithm="xgboost", params={"n_estimators": 50}))
    s = Scorer(r["artifact"])
    for drift, expected in ((0.0, {"estable", "advertencia"}), (2.0, {"critico"})):
        b = make(3000, 0.01, seed=99, drift=drift)
        out = s.score(b.drop(columns="Class"), explain=False)
        rep = compute_drift(r["artifact"]["drift_reference"], out["X_raw"], out["proba"], s.threshold, b["Class"],
                            r["artifact"]["test_metrics"])
        assert rep["status"] in expected, (drift, rep["status"], rep["top_features"][:3])
