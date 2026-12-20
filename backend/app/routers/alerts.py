"""RF-04/RF-06 · Cola de alertas priorizadas y resolución por el analista."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session, joinedload

from ..audit import write_audit
from ..db import get_session
from ..models_db import Alert, Score, TrainedModel, Transaction, User
from ..security import CAN_RESOLVE, get_current_user, require_roles
from ..services import explanation_for, utcnow

router = APIRouter(prefix="/alerts", tags=["alertas"])


class ResolveIn(BaseModel):
    status: Literal["fraude_confirmado", "falso_positivo", "en_revision"]
    notes: str = ""


def alert_out(a: Alert, full: bool = False, s: Session | None = None, actor: str | None = None) -> dict:
    sc: Score = a.score
    tx: Transaction = sc.transaction
    expl = explanation_for(s, sc, actor) if s is not None else sc.explanation
    out = {"id": a.id, "priority": round(a.priority, 6), "level": a.level, "status": a.status,
           "probability": sc.probability, "threshold": sc.threshold, "model_id": sc.model_id,
           "transaction_id": tx.id, "external_id": tx.external_id, "batch_id": tx.batch_id,
           "amount": tx.payload.get("Amount"), "created_at": a.created_at, "resolved_at": a.resolved_at,
           "analyst_id": a.analyst_id, "notes": a.notes,
           "top_feature": expl[0].get("feature") if expl else None}
    if full:
        out |= {"explanation": expl, "transaction": tx.payload, "true_label": tx.label,
                "latency_ms": sc.latency_ms}
    return out


@router.get("")
def list_alerts(status: str | None = None, level: str | None = None, min_prob: float = 0.0, batch_id: int | None = None,
                limit: int = Query(50, ge=1), offset: int = Query(0, ge=0), _: User = Depends(get_current_user), s: Session = Depends(get_session)):
    q = (s.query(Alert).join(Score).join(Transaction)
         .options(joinedload(Alert.score).joinedload(Score.transaction)))
    if status:
        q = q.filter(Alert.status == status)
    if level:
        q = q.filter(Alert.level == level)
    if min_prob:
        q = q.filter(Alert.priority >= min_prob)
    if batch_id:
        q = q.filter(Transaction.batch_id == batch_id)
    total = q.count()
    rows = q.order_by(Alert.priority.desc(), Alert.id.desc()).offset(offset).limit(min(limit, 500)).all()
    return {"total": total, "items": [alert_out(a, s=s) for a in rows]}


@router.get("/{alert_id}")
def get_alert(alert_id: int, user: User = Depends(get_current_user), s: Session = Depends(get_session)):
    a = s.get(Alert, alert_id)
    if not a:
        raise HTTPException(404, "Alerta no encontrada")
    out = alert_out(a, full=True, s=s, actor=user.email)  # calcula SHAP a demanda si falta (OE4)
    m = s.get(TrainedModel, a.score.model_id)
    out["model_version"] = m.version if m else None
    return out


@router.post("/{alert_id}/resolve")
def resolve(alert_id: int, data: ResolveIn, user: User = Depends(require_roles(*CAN_RESOLVE)),
            s: Session = Depends(get_session)):
    a = s.get(Alert, alert_id)
    if not a:
        raise HTTPException(404, "Alerta no encontrada")
    previous = a.status
    a.status, a.notes, a.analyst_id = data.status, data.notes, user.id
    a.resolved_at = utcnow() if data.status != "en_revision" else None
    tx = a.score.transaction
    if data.status in ("fraude_confirmado", "falso_positivo"):
        # La resolución se convierte en etiqueta para reentrenamiento (retroalimentación, RF-10)
        tx.label = 1 if data.status == "fraude_confirmado" else 0
        tx.label_source = "analista"
    write_audit(s, user.email, "alert_resolved", "alert", a.id,
                {"previous_status": previous, "status": data.status, "notes": data.notes,
                 "transaction_id": tx.id, "probability": a.score.probability, "model_id": a.score.model_id,
                 "threshold": a.score.threshold, "explanation": explanation_for(s, a.score)})
    s.commit()
    return alert_out(a, full=True, s=s)
