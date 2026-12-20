"""RF-09 indicadores · OE2 deriva · RF-07 bitácora."""
from __future__ import annotations

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..audit import verify_chain
from ..db import get_session
from ..models_db import Alert, AuditLog, Batch, DriftReport, Score, TrainedModel, Transaction, User
from ..security import CAN_AUDIT, get_current_user, require_roles

router = APIRouter(tags=["monitoreo y auditoría"])


@router.get("/metrics/overview")
def overview(_: User = Depends(get_current_user), s: Session = Depends(get_session)):
    active = s.query(TrainedModel).filter(TrainedModel.is_active.is_(True)).first()
    by_status = dict(s.query(Alert.status, func.count()).group_by(Alert.status).all())
    by_level = dict(s.query(Alert.level, func.count()).group_by(Alert.level).all())
    n_scores = s.query(func.count(Score.id)).scalar() or 0
    confirmed = by_status.get("fraude_confirmado", 0)
    fp = by_status.get("falso_positivo", 0)
    # "Pérdidas evitadas": monto de las alertas confirmadas como fraude
    prevented = 0.0
    for (payload,) in (s.query(Transaction.payload).join(Score, Score.transaction_id == Transaction.id)
                       .join(Alert, Alert.score_id == Score.id).filter(Alert.status == "fraude_confirmado")):
        prevented += float(payload.get("Amount") or 0)
    # Latencia de la ruta en línea (RNF-01): sólo transacciones puntuadas individualmente por la API
    lat = [r[0] for r in s.query(Score.latency_ms).join(Transaction, Score.transaction_id == Transaction.id)
           .join(Batch, Transaction.batch_id == Batch.id)
           .filter(Score.latency_ms.isnot(None), Batch.source == "api")
           .order_by(Score.id.desc()).limit(5000)]
    last_drift = s.query(DriftReport).order_by(DriftReport.id.desc()).first()
    return {
        "active_model": None if not active else {"id": active.id, "version": active.version,
                                                 "algorithm": active.algorithm, "threshold": active.threshold,
                                                 "metrics": active.metrics.get("test", {})},
        "transactions_scored": n_scores,
        "batches": s.query(func.count(Batch.id)).scalar() or 0,
        "alerts_total": sum(by_status.values()), "alerts_by_status": by_status, "alerts_by_level": by_level,
        "observed_precision": round(confirmed / (confirmed + fp), 4) if confirmed + fp else None,
        "prevented_amount": round(prevented, 2),
        "latency_ms_p50": round(float(np.percentile(lat, 50)), 3) if lat else None,
        "latency_ms_p95": round(float(np.percentile(lat, 95)), 3) if lat else None,
        "last_drift": None if not last_drift else {"id": last_drift.id, "status": last_drift.status,
                                                   "batch_id": last_drift.batch_id,
                                                   "created_at": last_drift.created_at},
    }


@router.get("/batches")
def list_batches(_: User = Depends(get_current_user), s: Session = Depends(get_session)):
    return [{"id": b.id, "source": b.source, "name": b.name, "model_id": b.model_id, "n_rows": b.n_rows,
             "n_alerts": b.n_alerts, "has_labels": b.has_labels, "created_at": b.created_at}
            for b in s.query(Batch).order_by(Batch.id.desc()).limit(200)]


@router.get("/drift-reports")
def list_drift(_: User = Depends(get_current_user), s: Session = Depends(get_session)):
    out = []
    for d in s.query(DriftReport).order_by(DriftReport.id.desc()).limit(200):
        r = d.report
        out.append({"id": d.id, "model_id": d.model_id, "batch_id": d.batch_id, "status": d.status,
                    "prediction_psi": d.prediction_psi, "n_rows": r.get("n_rows"),
                    "n_features_high": r.get("n_features_high"), "degraded": r.get("degraded"),
                    "recall": (r.get("performance") or {}).get("recall"), "created_at": d.created_at})
    return out


@router.get("/drift-reports/{report_id}")
def get_drift(report_id: int, _: User = Depends(get_current_user), s: Session = Depends(get_session)):
    d = s.get(DriftReport, report_id)
    if not d:
        raise HTTPException(404, "Reporte no encontrado")
    return {"id": d.id, "model_id": d.model_id, "batch_id": d.batch_id, "status": d.status,
            "created_at": d.created_at, "report": d.report}


@router.get("/audit")
def audit(limit: int = Query(100, ge=1), offset: int = Query(0, ge=0), action: str | None = None,
          _: User = Depends(require_roles(*CAN_AUDIT)), s: Session = Depends(get_session)):
    q = s.query(AuditLog)
    if action:
        q = q.filter(AuditLog.action == action)
    total = q.count()
    rows = q.order_by(AuditLog.id.desc()).offset(offset).limit(min(limit, 500)).all()
    return {"total": total, "items": [{"id": e.id, "ts": e.ts, "actor": e.actor, "action": e.action,
                                       "entity": e.entity, "entity_id": e.entity_id, "payload": e.payload,
                                       "hash": e.hash, "prev_hash": e.prev_hash} for e in rows]}


@router.get("/audit/verify")
def audit_verify(_: User = Depends(require_roles(*CAN_AUDIT)), s: Session = Depends(get_session)):
    return verify_chain(s)
