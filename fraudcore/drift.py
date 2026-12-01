"""OE2 · Detección oportuna de la pérdida de efectividad del modelo.

Tres señales por micro-lote:
  1. Deriva de datos: PSI y prueba KS por variable frente a la referencia de entrenamiento.
  2. Deriva en transacciones de mayor riesgo: PSI de las transacciones con puntaje alto
     frente a los fraudes del entrenamiento (¿cambió el patrón de fraude?).
  3. Efectividad: si el lote trae etiquetas, se comparan recall / AUC-PR con las del test.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import ks_2samp

PSI_MODERATE = 0.10
PSI_HIGH = 0.25
RECALL_DROP_ALERT = 0.10


def _edges(values: np.ndarray, bins: int = 10) -> list[float]:
    q = np.unique(np.quantile(values[~np.isnan(values)], np.linspace(0, 1, bins + 1)))
    if len(q) < 3:
        v = float(np.nanmedian(values))
        q = np.array([v - 1e-9, v, v + 1e-9])
    q[0], q[-1] = -np.inf, np.inf
    return q.tolist()


def _props(values: np.ndarray, edges: list[float]) -> np.ndarray:
    counts, _ = np.histogram(values[~np.isnan(values)], bins=np.array(edges))
    return counts / max(counts.sum(), 1)


def psi(expected: np.ndarray, actual: np.ndarray, eps: float = 1e-4) -> float:
    e = np.clip(np.asarray(expected, float), eps, None)
    a = np.clip(np.asarray(actual, float), eps, None)
    return float(np.sum((a - e) * np.log(a / e)))


def build_reference(X_raw: pd.DataFrame, y: pd.Series, proba: np.ndarray, seed: int = 42,
                    max_sample: int = 2000) -> dict:
    """Referencia de deriva. `X_raw`/`y` son las variables del entrenamiento; `proba` deben ser
    probabilidades FUERA DE MUESTRA (validación): las predicciones sobre el propio entrenamiento son
    más extremas en modelos que sobreajustan y producirían falsas alarmas de deriva en predicciones."""
    rng = np.random.default_rng(seed)
    ref = {"features": {}, "fraud_features": {}}
    fraud_mask = (np.asarray(y) == 1)
    for c in X_raw.columns:
        v = X_raw[c].to_numpy(dtype=float)
        edges = _edges(v)
        sample = v[rng.choice(len(v), size=min(max_sample, len(v)), replace=False)]
        ref["features"][c] = {"edges": edges, "props": _props(v, edges).tolist(),
                              "sample": np.round(sample, 6).tolist()}
        vf = v[fraud_mask]
        if len(vf) >= 10:
            ef = _edges(vf, bins=5)
            ref["fraud_features"][c] = {"edges": ef, "props": _props(vf, ef).tolist()}
    pe = _edges(np.asarray(proba, float))
    ref["proba"] = {"edges": pe, "props": _props(np.asarray(proba, float), pe).tolist()}
    return ref


def _level(v: float) -> str:
    return "alto" if v >= PSI_HIGH else ("moderado" if v >= PSI_MODERATE else "estable")


def compute_drift(ref: dict, X_raw: pd.DataFrame, proba: np.ndarray, threshold: float,
                  y: pd.Series | None = None, baseline_metrics: dict | None = None) -> dict:
    features = {}
    for c, r in ref["features"].items():
        if c not in X_raw.columns:
            continue
        v = X_raw[c].to_numpy(dtype=float)
        p = psi(r["props"], _props(v, r["edges"]))
        ks = ks_2samp(np.asarray(r["sample"]), v[~np.isnan(v)]) if len(v) > 1 else None
        features[c] = {"psi": round(p, 4), "level": _level(p),
                       "ks_stat": round(float(ks.statistic), 4) if ks else None,
                       "ks_pvalue": float(ks.pvalue) if ks else None}

    proba = np.asarray(proba, float)
    pred_psi = psi(ref["proba"]["props"], _props(proba, ref["proba"]["edges"]))

    # Transacciones de mayor riesgo del lote frente a los fraudes de entrenamiento
    high = X_raw[proba >= threshold]
    high_risk = {}
    if len(high) >= 10:
        for c, r in ref.get("fraud_features", {}).items():
            if c in high.columns:
                p = psi(r["props"], _props(high[c].to_numpy(dtype=float), r["edges"]))
                high_risk[c] = round(p, 4)
    high_risk_top = sorted(high_risk.items(), key=lambda kv: -kv[1])[:10]

    performance = None
    degraded = False
    if y is not None and len(np.unique(y)) == 2:
        from .evaluation import compute_metrics
        performance = compute_metrics(y, proba, threshold)
        if baseline_metrics:
            drop = (baseline_metrics.get("recall") or 0) - performance["recall"]
            performance["recall_drop"] = round(drop, 4)
            degraded = drop >= RECALL_DROP_ALERT

    n_high = sum(1 for f in features.values() if f["level"] == "alto")
    n_mod = sum(1 for f in features.values() if f["level"] == "moderado")
    top = sorted(features.items(), key=lambda kv: -kv[1]["psi"])[:10]
    if degraded or pred_psi >= PSI_HIGH or n_high >= 3:
        status = "critico"
    elif n_high or n_mod >= 3 or pred_psi >= PSI_MODERATE:
        status = "advertencia"
    else:
        status = "estable"
    recommendation = {
        "critico": "Pérdida de efectividad probable: revisar alertas y reentrenar con datos recientes (RF-10).",
        "advertencia": "Cambios en la distribución: monitorear los próximos lotes y validar con etiquetas.",
        "estable": "Sin cambios relevantes respecto del entrenamiento.",
    }[status]
    return {
        "status": status, "recommendation": recommendation, "n_rows": int(len(X_raw)),
        "prediction_psi": round(pred_psi, 4), "n_features_high": n_high, "n_features_moderate": n_mod,
        "top_features": [{"feature": k, **v} for k, v in top],
        "high_risk_psi_top": [{"feature": k, "psi": v} for k, v in high_risk_top],
        "high_risk_rows": int(len(high)), "performance": performance, "degraded": degraded,
        "features": features,
    }
