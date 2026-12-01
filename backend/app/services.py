"""Servicios compartidos: caché del modelo activo y lógica de puntuación + alertas + deriva."""
from __future__ import annotations

import threading
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from fastapi import HTTPException
from sqlalchemy.orm import Session

from fraudcore.drift import compute_drift
from fraudcore.schema import SchemaError
from fraudcore.scoring import Scorer, load_artifact, priority_level

from .audit import write_audit
from .config import settings
from .models_db import Alert, Batch, DriftReport, Score, ScoreExplanation, TrainedModel, Transaction


INSERT_CHUNK = 20_000  # filas por transacción de escritura al guardar un lote


class ModelCache:
    """Mantiene en memoria el modelo activo (ruta en línea de baja latencia, RNF-01)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._scorers: dict[int, Scorer] = {}

    def get(self, model: TrainedModel) -> Scorer:
        with self._lock:
            sc = self._scorers.get(model.id)
            if sc is None:
                sc = Scorer(load_artifact(model.artifact_path))
                self._scorers = {model.id: sc} | {k: v for k, v in list(self._scorers.items())[:2]}
            return sc


cache = ModelCache()


def active_model(s: Session) -> TrainedModel:
    m = s.query(TrainedModel).filter(TrainedModel.is_active.is_(True)).first()
    if not m:
        raise HTTPException(409, "No hay un modelo activo. Entrene y promueva un modelo primero.")
    return m


def explanation_for(s: Session, score: Score, actor: str | None = None) -> list | None:
    """Explicación SHAP de una puntuación. Si se guardó al puntuar, se devuelve esa; si no (alertas de lote
    fuera del tope MAX_BATCH_EXPLANATIONS), se calcula a demanda con el mismo modelo y la misma transacción,
    se guarda en score_explanations y queda en la bitácora. Devuelve None si el artefacto ya no existe."""
    if score.explanation:
        return score.explanation
    stored = s.get(ScoreExplanation, score.id)
    if stored:
        return stored.explanation
    if actor is None:
        return None
    model = s.get(TrainedModel, score.model_id)
    try:
        scorer = cache.get(model)
        result = scorer.score(pd.DataFrame([score.transaction.payload]), explain=True)
    except (OSError, SchemaError, AttributeError):
        return None
    expl = result["explanations"][0]
    s.add(ScoreExplanation(score_id=score.id, explanation=expl))
    write_audit(s, actor, "explanation_computed", "score", score.id,
                {"model_id": score.model_id, "transaction_id": score.transaction_id, "on_demand": True})
    s.commit()
    return expl


def _clean_payload(row: dict) -> dict:
    out = {}
    for k, v in row.items():
        if isinstance(v, (np.floating, float)):
            out[k] = None if np.isnan(v) else float(v)
        elif isinstance(v, (np.integer,)):
            out[k] = int(v)
        else:
            out[k] = v
    return out


def score_frame(s: Session, df: pd.DataFrame, actor, source: str, name: str = "",
                explain_all: bool = False, external_ids: list | None = None, target: str = "Class",
                model: TrainedModel | None = None) -> dict:
    """Puntúa un DataFrame (1..N filas), registra transacciones, puntuaciones, alertas y bitácora.
    Si el lote trae la columna objetivo, se usa para medir la efectividad (OE2)."""
    model = model or active_model(s)
    scorer = cache.get(model)
    labels = None
    if target in df.columns:
        labels = pd.to_numeric(df[target], errors="coerce")
        features_df = df.drop(columns=[target])
    else:
        features_df = df
    t0 = time.perf_counter()
    try:
        result = scorer.score(features_df, explain=False)
        proba, preds = result["proba"], result["pred"]
        idx = np.arange(len(df)) if explain_all else np.where(preds == 1)[0]
        # SHAP para las alertas de mayor prioridad (tope configurable para lotes grandes)
        idx = idx[np.argsort(-proba[idx])][: settings.MAX_BATCH_EXPLANATIONS]
        scorer.explain_rows(result, idx)
    except SchemaError as e:
        raise HTTPException(422, str(e))
    elapsed_ms = (time.perf_counter() - t0) * 1000
    per_tx_ms = elapsed_ms / max(len(df), 1)

    batch = Batch(source=source, name=name, model_id=model.id, n_rows=len(df),
                  has_labels=bool(labels is not None and labels.notna().any()), created_by=actor.id)
    s.add(batch)
    s.commit()
    batch_id = batch.id

    # Inserciones masivas por bloques: cada bloque se confirma por separado para no retener el bloqueo de
    # escritura de SQLite durante todo el lote (el worker y otros usuarios pueden escribir entre bloques).
    feat_cols = [c for c in df.columns if c != target]
    feats = features_df[feat_cols]
    items, n_alerts = [], 0
    for start in range(0, len(df), INSERT_CHUNK):
        stop = min(start + INSERT_CHUNK, len(df))
        records = feats.iloc[start:stop].to_dict(orient="records")
        txs = []
        for off, row in enumerate(records):
            i = start + off
            lab = None if labels is None or pd.isna(labels.iloc[i]) else int(labels.iloc[i])
            txs.append(Transaction(batch_id=batch_id, payload=_clean_payload(row), label=lab,
                                   label_source="lote" if lab is not None else None,
                                   external_id=str(external_ids[i]) if external_ids and external_ids[i] is not None else None))
        s.add_all(txs)
        s.flush()
        scores = [Score(transaction_id=tx.id, model_id=model.id, probability=float(proba[start + off]),
                        predicted_class=int(preds[start + off]), threshold=scorer.threshold,
                        latency_ms=round(per_tx_ms, 3), explanation=result["explanations"][start + off])
                  for off, tx in enumerate(txs)]
        s.add_all(scores)
        s.flush()
        alerts = {off: Alert(score_id=scores[off].id, priority=float(proba[start + off]),
                             level=priority_level(float(proba[start + off])))
                  for off in map(int, np.where(preds[start:stop] == 1)[0])}
        s.add_all(list(alerts.values()))
        s.flush()
        n_alerts += len(alerts)
        for off, tx in enumerate(txs):
            i = start + off
            p, pred = float(proba[i]), int(preds[i])
            items.append({"transaction_id": tx.id, "external_id": tx.external_id, "probability": round(p, 6),
                          "predicted_class": pred, "label": "fraudulenta" if pred else "legítima",
                          "priority": priority_level(p) if pred else None,
                          "alert_id": alerts[off].id if off in alerts else None,
                          "explanation": result["explanations"][i]})
        s.commit()
        s.expunge_all()  # libera memoria de los objetos ya confirmados
    batch = s.get(Batch, batch_id)
    batch.n_alerts = n_alerts

    drift = None
    if len(df) >= 50:  # micro-lote: monitoreo de deriva y efectividad (OE2)
        rep = compute_drift(scorer.artifact["drift_reference"], result["X_raw"], result["proba"], scorer.threshold,
                            labels if batch.has_labels else None, scorer.artifact.get("test_metrics"))
        dr = DriftReport(model_id=model.id, batch_id=batch.id, status=rep["status"],
                         prediction_psi=rep["prediction_psi"], report=rep)
        s.add(dr)
        s.flush()
        drift = {"id": dr.id, "status": rep["status"], "recommendation": rep["recommendation"],
                 "prediction_psi": rep["prediction_psi"], "performance": rep["performance"]}

    write_audit(s, actor.email, "score", "batch", batch.id, {
        "source": source, "model_id": model.id, "model_version": model.version, "threshold": scorer.threshold,
        "rows": len(df), "alerts": n_alerts, "latency_ms_per_tx": round(per_tx_ms, 3),
        "transaction_ids": [items[0]["transaction_id"], items[-1]["transaction_id"]] if items else [],
        "drift_status": drift["status"] if drift else None})
    s.commit()
    return {"batch_id": batch.id, "model_id": model.id, "model_version": model.version,
            "threshold": scorer.threshold, "rows": len(df), "alerts": n_alerts,
            "latency_ms_total": round(elapsed_ms, 2), "latency_ms_per_tx": round(per_tx_ms, 3),
            "drift": drift, "items": items}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
