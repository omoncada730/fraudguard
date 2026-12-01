"""Entrenamiento reproducible (OE3, RNF-06, CRISP-DM: preparación → modelado → evaluación).

Protocolo (§4.5 del informe):
  1. Partición estratificada entrenamiento / validación / prueba.
  2. Preprocesador ajustado sólo con entrenamiento.
  3. Remuestreo sólo sobre entrenamiento (prueba conserva la prevalencia real).
  4. Umbral elegido en validación; métricas finales en prueba intacta.
"""
from __future__ import annotations

import hashlib
import platform
import time
from dataclasses import asdict, dataclass, field
from typing import Callable

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split

from . import __version__
from .drift import build_reference
from .evaluation import choose_threshold, compute_metrics, pr_curve
from .explain import Explainer, global_importance
from .preprocessing import add_derived_features, build_preprocessor, clean
from .registry import CATALOG, build_model, coerce_params
from .resampling import resample
from .schema import DEFAULT_TARGET, SchemaError, feature_columns, validate_training_frame


@dataclass
class TrainConfig:
    algorithm: str
    params: dict = field(default_factory=dict)
    resampling: str = "none"
    seed: int = 42
    test_size: float = 0.2
    val_size: float = 0.2
    threshold_strategy: str = "f1"
    target_recall: float = 0.85
    target: str = DEFAULT_TARGET


def _hash_frame(df: pd.DataFrame) -> str:
    return hashlib.sha256(pd.util.hash_pandas_object(df, index=True).values.tobytes()).hexdigest()[:16]


def train(df: pd.DataFrame, cfg: TrainConfig, progress: Callable[[int, str], None] | None = None) -> dict:
    """Entrena y evalúa. Devuelve {'artifact': ..., 'report': ...}."""
    log = progress or (lambda pct, msg: None)
    t0 = time.perf_counter()
    np.random.seed(cfg.seed)
    params = coerce_params(cfg.algorithm, cfg.params)

    log(5, "Validando esquema")
    errors = validate_training_frame(df, cfg.target)
    if errors:
        raise SchemaError("; ".join(errors))
    df, clean_log = clean(df, cfg.target)
    base_features = feature_columns(df, cfg.target)
    df = add_derived_features(df)
    features = feature_columns(df, cfg.target)
    X, y = df[features], df[cfg.target].astype(int)

    log(10, "Partición estratificada entrenamiento/validación/prueba")
    X_tmp, X_test, y_tmp, y_test = train_test_split(X, y, test_size=cfg.test_size, stratify=y, random_state=cfg.seed)
    val_rel = cfg.val_size / (1 - cfg.test_size)
    X_train, X_val, y_train, y_val = train_test_split(X_tmp, y_tmp, test_size=val_rel, stratify=y_tmp,
                                                      random_state=cfg.seed)
    test_hash_before = _hash_frame(X_test)

    log(20, "Ajustando preprocesador con entrenamiento")
    pre = build_preprocessor(features)
    Xt_train = pre.fit_transform(X_train)
    Xt_val, Xt_test = pre.transform(X_val), pre.transform(X_test)

    log(30, f"Remuestreo '{cfg.resampling}' sólo en entrenamiento")
    Xr, yr = resample(Xt_train, y_train, cfg.resampling, cfg.seed)

    log(40, f"Entrenando {CATALOG[cfg.algorithm]['label']} con {len(Xr):,} filas")
    pos_weight = float((yr == 0).sum() / max((yr == 1).sum(), 1))
    model = build_model(cfg.algorithm, params, cfg.seed, pos_weight_hint=pos_weight)
    t_fit = time.perf_counter()
    model.fit(Xr, yr)
    fit_seconds = time.perf_counter() - t_fit

    log(70, "Seleccionando umbral en validación")
    p_val = model.predict_proba(Xt_val)[:, 1]
    threshold = choose_threshold(y_val, p_val, cfg.threshold_strategy, cfg.target_recall)

    log(80, "Evaluando en conjunto de prueba intacto")
    t_inf = time.perf_counter()
    p_test = model.predict_proba(Xt_test)[:, 1]
    inf_ms = (time.perf_counter() - t_inf) * 1000 / max(len(Xt_test), 1)
    test_metrics = compute_metrics(y_test, p_test, threshold)
    val_metrics = compute_metrics(y_val, p_val, threshold)
    assert _hash_frame(X_test) == test_hash_before, "El conjunto de prueba fue modificado"

    log(88, "Calculando explicaciones SHAP globales")
    rng = np.random.default_rng(cfg.seed)
    bg_idx = rng.choice(len(Xt_train), size=min(200, len(Xt_train)), replace=False)
    artifact = {
        "fraudcore_version": __version__,
        "algorithm": cfg.algorithm, "params": params, "config": asdict(cfg),
        "explainer": CATALOG[cfg.algorithm]["explainer"],
        "base_features": base_features, "features": features, "target": cfg.target,
        "preprocessor": pre, "model": model, "threshold": float(threshold),
        "shap_background": Xt_train.iloc[bg_idx],
    }
    importance = []
    try:
        expl = Explainer(artifact)
        sample = Xt_test.iloc[rng.choice(len(Xt_test), size=min(300 if artifact["explainer"] != "kernel" else 40,
                                                                 len(Xt_test)), replace=False)]
        importance = global_importance(expl, sample)
    except Exception as e:  # la explicación global no debe impedir registrar el modelo
        log(90, f"Aviso: no se pudo calcular SHAP global ({e})")

    log(94, "Construyendo referencia para monitoreo de deriva")
    # Variables de referencia: entrenamiento. Probabilidades de referencia: validación (fuera de muestra),
    # para no comparar datos nuevos contra predicciones sobreajustadas del propio entrenamiento.
    artifact["drift_reference"] = build_reference(X_train, y_train, p_val, cfg.seed)
    artifact["test_metrics"] = test_metrics

    report = {
        "metrics": {"test": test_metrics, "validation": val_metrics},
        "pr_curve": pr_curve(y_test, p_test),
        "global_importance": importance,
        "threshold": float(threshold),
        "split": {"train": int(len(X_train)), "val": int(len(X_val)), "test": int(len(X_test)),
                  "train_fraud": int(y_train.sum()), "val_fraud": int(y_val.sum()), "test_fraud": int(y_test.sum()),
                  "train_after_resampling": int(len(Xr)), "train_fraud_after_resampling": int((yr == 1).sum()),
                  "test_hash": test_hash_before},
        "cleaning": clean_log,
        "features": features,
        "timing": {"fit_seconds": round(fit_seconds, 3), "total_seconds": round(time.perf_counter() - t0, 3),
                   "inference_ms_per_tx": round(inf_ms, 4)},
        "environment": {"python": platform.python_version(), "fraudcore": __version__},
        "config": asdict(cfg) | {"params": params},
    }
    log(100, "Entrenamiento finalizado")
    return {"artifact": artifact, "report": report}
