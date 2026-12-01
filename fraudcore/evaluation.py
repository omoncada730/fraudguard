"""Métricas para clases desbalanceadas (OE3, RF-09). La exactitud se reporta sólo como
referencia: con <0,2 % de fraudes un clasificador trivial supera el 99,8 %."""
from __future__ import annotations

import numpy as np
from sklearn.metrics import (accuracy_score, average_precision_score, confusion_matrix, f1_score,
                             matthews_corrcoef, precision_recall_curve, precision_score, recall_score,
                             roc_auc_score)


def compute_metrics(y_true, proba, threshold: float) -> dict:
    y_true = np.asarray(y_true).astype(int)
    proba = np.asarray(proba, dtype=float)
    y_pred = (proba >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    both = len(np.unique(y_true)) == 2
    return {
        "threshold": float(threshold),
        "precision": float(precision_score(y_true, y_pred, zero_division=0)),
        "recall": float(recall_score(y_true, y_pred, zero_division=0)),
        "f1": float(f1_score(y_true, y_pred, zero_division=0)),
        "auc_pr": float(average_precision_score(y_true, proba)) if both else None,
        "auc_roc": float(roc_auc_score(y_true, proba)) if both else None,
        "mcc": float(matthews_corrcoef(y_true, y_pred)) if both else 0.0,
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "confusion": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
        "n": int(len(y_true)),
        "n_fraud": int(y_true.sum()),
        "alerts": int(y_pred.sum()),
    }


def pr_curve(y_true, proba, points: int = 101) -> dict:
    """Curva PR con precisión interpolada sobre una grilla uniforme de recall
    (máxima precisión alcanzable con recall ≥ r), forma estándar de graficarla."""
    precision, recall, _ = precision_recall_curve(y_true, proba)
    grid = np.linspace(0, 1, points)
    interp = [float(precision[recall >= r].max()) if np.any(recall >= r) else 0.0 for r in grid]
    return {"precision": np.round(interp, 4).tolist(), "recall": grid.round(4).tolist()}


def choose_threshold(y_val, proba_val, strategy: str = "f1", target_recall: float = 0.85) -> float:
    """Selecciona el umbral en VALIDACIÓN (nunca en prueba)."""
    precision, recall, thr = precision_recall_curve(y_val, proba_val)
    precision, recall = precision[:-1], recall[:-1]
    if len(thr) == 0:
        return 0.5
    if strategy == "recall":
        ok = np.where(recall >= target_recall)[0]
        if len(ok):
            # entre los umbrales que cumplen el recall, el más alto (menos falsos positivos)
            return float(thr[ok[-1]])
    f1 = 2 * precision * recall / np.clip(precision + recall, 1e-12, None)
    return float(thr[int(np.nanargmax(f1))])
