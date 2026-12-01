"""RF-01/RF-03 · Puntuación en línea, por lote (archivo) y en micro-lotes JSON (OE1)."""
from __future__ import annotations

import io

import pandas as pd
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..db import get_session
from ..models_db import User
from ..security import CAN_SCORE, require_roles
from ..services import score_frame

router = APIRouter(tags=["puntuación"])


class TransactionIn(BaseModel):
    external_id: str | None = None
    features: dict = Field(..., description="Atributos de la transacción (p. ej. Time, V1..V28, Amount)",
                           examples=[{"Time": 406.0, "V1": -2.31, "V2": 1.95, "V3": -1.6, "Amount": 0.0}])


class MicroBatchIn(BaseModel):
    name: str = "micro-lote API"
    transactions: list[dict] = Field(..., min_length=1, max_length=10000,
                                     description="Lista de transacciones; puede incluir la etiqueta 'Class' para medir efectividad")
    external_id_field: str | None = None


@router.post("/score")
def score_one(tx: TransactionIn, user: User = Depends(require_roles(*CAN_SCORE)), s: Session = Depends(get_session)):
    """Puntúa una transacción en línea y devuelve probabilidad, clase, explicación SHAP y alerta."""
    df = pd.DataFrame([tx.features])
    res = score_frame(s, df, user, "api", "transacción en línea", explain_all=True,
                      external_ids=[tx.external_id])
    item = res["items"][0]
    return {"transaction_id": item["transaction_id"], "external_id": item["external_id"],
            "probability": item["probability"], "predicted_class": item["predicted_class"], "label": item["label"],
            "threshold": res["threshold"], "priority": item["priority"], "alert_id": item["alert_id"],
            "model_id": res["model_id"], "model_version": res["model_version"],
            "explanation": item["explanation"], "latency_ms": res["latency_ms_total"]}


def _summary(res: dict, max_items: int = 200) -> dict:
    alerts = sorted([i for i in res["items"] if i["alert_id"]], key=lambda i: -i["probability"])
    return {k: v for k, v in res.items() if k != "items"} | {"top_alerts": alerts[:max_items]}


@router.post("/score/batch")
def score_batch(file: UploadFile = File(...), name: str = Form(""), target_column: str = Form("Class"),
                user: User = Depends(require_roles(*CAN_SCORE)), s: Session = Depends(get_session)):
    """Puntúa un archivo CSV como micro-lote. Si incluye la columna objetivo, se mide la efectividad."""
    try:
        df = pd.read_csv(io.BytesIO(file.file.read()))
    except Exception as e:
        raise HTTPException(422, f"No se pudo leer el CSV: {e}")
    if df.empty:
        raise HTTPException(422, "Archivo vacío")
    ext = df.pop("external_id").astype(str).tolist() if "external_id" in df.columns else None
    res = score_frame(s, df, user, "file", name or file.filename, external_ids=ext, target=target_column)
    return _summary(res)


@router.post("/ingest/micro-batch")
def ingest_micro_batch(data: MicroBatchIn, user: User = Depends(require_roles(*CAN_SCORE)),
                       s: Session = Depends(get_session)):
    """OE1 · Flujo integrado de alimentación: transacciones (y etiquetas, si existen) llegan en micro-lotes."""
    df = pd.DataFrame(data.transactions)
    ext = df.pop(data.external_id_field).astype(str).tolist() if data.external_id_field in df.columns else None
    res = score_frame(s, df, user, "micro_batch", data.name, external_ids=ext)
    return _summary(res)
