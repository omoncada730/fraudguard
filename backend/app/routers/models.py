"""Core de modelos: catálogo, definiciones (configuraciones), trabajos de entrenamiento,
comparación y promoción controlada (OE3, RF-09, RF-10)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from fraudcore.registry import CATALOG, coerce_params, public_catalog
from fraudcore.resampling import STRATEGIES

from ..audit import write_audit
from ..config import settings
from ..db import get_session
from ..models_db import Dataset, ModelConfig, TrainedModel, TrainingJob, User
from ..security import CAN_TRAIN, get_current_user, require_roles
from ..services import utcnow

router = APIRouter(tags=["modelos y entrenamiento"])


class ConfigIn(BaseModel):
    name: str
    algorithm: str
    params: dict = {}
    resampling: str = "none"
    seed: int = 42
    test_size: float = Field(0.2, gt=0.05, lt=0.5)
    val_size: float = Field(0.2, gt=0.05, lt=0.5)
    threshold_strategy: str = "f1"
    target_recall: float = Field(0.85, gt=0, le=1)


class JobIn(BaseModel):
    dataset_id: int
    config_id: int


class PromoteIn(BaseModel):
    force: bool = False
    reason: str = ""


def cfg_out(c: ModelConfig) -> dict:
    return {"id": c.id, "name": c.name, "algorithm": c.algorithm, "algorithm_label": CATALOG[c.algorithm]["label"],
            "params": c.params, "resampling": c.resampling, "seed": c.seed, "test_size": c.test_size,
            "val_size": c.val_size, "threshold_strategy": c.threshold_strategy, "target_recall": c.target_recall,
            "created_at": c.created_at}


def job_out(j: TrainingJob) -> dict:
    tm = None
    return {"id": j.id, "dataset_id": j.dataset_id, "dataset_name": j.dataset.name if j.dataset else None,
            "config_id": j.config_id, "config_name": j.config.name if j.config else None,
            "algorithm": j.config.algorithm if j.config else None, "status": j.status, "progress": j.progress,
            "log": j.log, "error": j.error, "created_at": j.created_at, "started_at": j.started_at,
            "finished_at": j.finished_at, "model": tm}


def tm_out(m: TrainedModel, full: bool = False) -> dict:
    out = {"id": m.id, "version": m.version, "algorithm": m.algorithm,
           "algorithm_label": CATALOG.get(m.algorithm, {}).get("label", m.algorithm), "dataset_id": m.dataset_id,
           "config_id": m.config_id, "job_id": m.job_id, "threshold": m.threshold, "metrics": m.metrics,
           "is_active": m.is_active, "promoted_at": m.promoted_at, "created_at": m.created_at,
           "meets_criteria": meets_criteria(m)}
    if full:
        out["report"] = m.report
    return out


def meets_criteria(m: TrainedModel) -> dict:
    t = (m.metrics or {}).get("test", {})
    recall, aucpr = t.get("recall") or 0, t.get("auc_pr") or 0
    return {"recall": recall >= settings.PROMOTE_MIN_RECALL, "auc_pr": aucpr >= settings.PROMOTE_MIN_AUC_PR,
            "min_recall": settings.PROMOTE_MIN_RECALL, "min_auc_pr": settings.PROMOTE_MIN_AUC_PR,
            "ok": recall >= settings.PROMOTE_MIN_RECALL and aucpr >= settings.PROMOTE_MIN_AUC_PR}


@router.get("/models/catalog")
def catalog(_: User = Depends(get_current_user)):
    return public_catalog()


@router.get("/model-configs")
def list_configs(_: User = Depends(get_current_user), s: Session = Depends(get_session)):
    return [cfg_out(c) for c in s.query(ModelConfig).order_by(ModelConfig.id.desc())]


@router.post("/model-configs", status_code=201)
def create_config(data: ConfigIn, user: User = Depends(require_roles(*CAN_TRAIN)), s: Session = Depends(get_session)):
    if data.algorithm not in CATALOG:
        raise HTTPException(422, "Algoritmo desconocido")
    if data.resampling not in STRATEGIES:
        raise HTTPException(422, "Estrategia de remuestreo desconocida")
    if data.threshold_strategy not in ("f1", "recall"):
        raise HTTPException(422, "Estrategia de umbral desconocida")
    if data.test_size + data.val_size >= 0.8:
        raise HTTPException(422, "Validación + prueba deben sumar menos de 0,8")
    try:
        params = coerce_params(data.algorithm, data.params)
    except ValueError as e:
        raise HTTPException(422, str(e))
    c = ModelConfig(**data.model_dump(exclude={"params"}), params=params, created_by=user.id)
    s.add(c)
    s.flush()
    write_audit(s, user.email, "model_config_created", "model_config", c.id, cfg_out(c))
    s.commit()
    return cfg_out(c)


@router.post("/training-jobs", status_code=201)
def create_job(data: JobIn, user: User = Depends(require_roles(*CAN_TRAIN)), s: Session = Depends(get_session)):
    if not s.get(Dataset, data.dataset_id) or not s.get(ModelConfig, data.config_id):
        raise HTTPException(404, "Dataset o configuración inexistente")
    j = TrainingJob(dataset_id=data.dataset_id, config_id=data.config_id, requested_by=user.id,
                    log="En cola; el worker lo tomará en segundos.\n")
    s.add(j)
    s.flush()
    write_audit(s, user.email, "training_requested", "training_job", j.id, data.model_dump())
    s.commit()
    s.refresh(j)
    return job_out(j)


@router.get("/training-jobs")
def list_jobs(_: User = Depends(get_current_user), s: Session = Depends(get_session)):
    jobs = s.query(TrainingJob).order_by(TrainingJob.id.desc()).limit(200).all()
    models = {m.job_id: m.id for m in s.query(TrainedModel.job_id, TrainedModel.id)}
    return [job_out(j) | {"model_id": models.get(j.id)} for j in jobs]


@router.get("/training-jobs/{job_id}")
def get_job(job_id: int, _: User = Depends(get_current_user), s: Session = Depends(get_session)):
    j = s.get(TrainingJob, job_id)
    if not j:
        raise HTTPException(404, "Trabajo no encontrado")
    m = s.query(TrainedModel).filter(TrainedModel.job_id == j.id).first()
    return job_out(j) | {"model_id": m.id if m else None}


@router.get("/trained-models")
def list_trained(_: User = Depends(get_current_user), s: Session = Depends(get_session)):
    return [tm_out(m) for m in s.query(TrainedModel).order_by(TrainedModel.id.desc())]


@router.get("/trained-models/{model_id}")
def get_trained(model_id: int, _: User = Depends(get_current_user), s: Session = Depends(get_session)):
    m = s.get(TrainedModel, model_id)
    if not m:
        raise HTTPException(404, "Modelo no encontrado")
    return tm_out(m, full=True)


@router.post("/trained-models/{model_id}/promote")
def promote(model_id: int, data: PromoteIn, user: User = Depends(require_roles(*CAN_TRAIN)),
            s: Session = Depends(get_session)):
    """RF-10: sólo se promueve si supera los umbrales de desempeño. Un administrador puede
    forzar la promoción con una justificación, que queda en la bitácora."""
    m = s.get(TrainedModel, model_id)
    if not m:
        raise HTTPException(404, "Modelo no encontrado")
    crit = meets_criteria(m)
    if not crit["ok"]:
        if not data.force:
            raise HTTPException(409, f"El modelo no cumple los criterios (recall ≥ {crit['min_recall']}, "
                                     f"AUC-PR ≥ {crit['min_auc_pr']}). Un administrador puede forzar con justificación.")
        if user.role != "admin" or len(data.reason.strip()) < 10:
            raise HTTPException(403, "Forzar la promoción requiere rol admin y una justificación (≥10 caracteres).")
    previous = s.query(TrainedModel).filter(TrainedModel.is_active.is_(True)).first()
    if previous:
        previous.is_active = False
    m.is_active, m.promoted_by, m.promoted_at = True, user.id, utcnow()
    write_audit(s, user.email, "model_promoted" if crit["ok"] else "model_promoted_override", "trained_model", m.id,
                {"version": m.version, "previous_model_id": previous.id if previous else None,
                 "metrics_test": m.metrics.get("test"), "criteria": crit, "reason": data.reason})
    s.commit()
    return tm_out(m)
