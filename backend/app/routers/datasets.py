"""RF-01 · Ingesta de datasets para entrenamiento y reentrenamiento con retroalimentación (RF-10)."""
from __future__ import annotations

import hashlib
import shutil
import uuid
from pathlib import Path

import pandas as pd
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from fraudcore.schema import profile, validate_training_frame

from ..audit import write_audit
from ..config import settings
from ..db import get_session
from ..models_db import Dataset, Transaction, User
from ..security import CAN_TRAIN, get_current_user, require_roles

router = APIRouter(prefix="/datasets", tags=["datasets"])


def ds_out(d: Dataset, full: bool = False) -> dict:
    out = {"id": d.id, "name": d.name, "original_filename": d.original_filename, "target_column": d.target_column,
           "rows": d.rows, "n_fraud": d.n_fraud, "fraud_rate": d.fraud_rate, "sha256": d.sha256,
           "parent_id": d.parent_id, "created_at": d.created_at}
    if full:
        out["profile"] = d.profile
    return out


def _register(s: Session, path: Path, name: str, original: str, target: str, user: User, parent_id=None) -> Dataset:
    try:
        df = pd.read_csv(path)
    except Exception as e:
        path.unlink(missing_ok=True)
        raise HTTPException(422, f"No se pudo leer el CSV: {e}")
    errors = validate_training_frame(df, target)
    if errors:
        path.unlink(missing_ok=True)
        raise HTTPException(422, " ".join(errors))
    prof = profile(df, target)
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    d = Dataset(name=name, file_path=str(path), original_filename=original, target_column=target, rows=prof["rows"],
                n_fraud=prof.get("n_fraud", 0), fraud_rate=prof.get("fraud_rate", 0.0), profile=prof, sha256=sha,
                parent_id=parent_id, uploaded_by=user.id)
    s.add(d)
    s.flush()
    write_audit(s, user.email, "dataset_uploaded", "dataset", d.id,
                {"name": name, "rows": d.rows, "n_fraud": d.n_fraud, "sha256": sha, "parent_id": parent_id})
    s.commit()
    return d


@router.post("", status_code=201)
def upload_dataset(file: UploadFile = File(...), name: str = Form(""), target_column: str = Form("Class"),
                   user: User = Depends(require_roles(*CAN_TRAIN)), s: Session = Depends(get_session)):
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(422, "Sólo se aceptan archivos .csv")
    dest = settings.UPLOAD_DIR / f"{uuid.uuid4().hex}.csv"
    with dest.open("wb") as f:
        shutil.copyfileobj(file.file, f, length=1024 * 1024)
    d = _register(s, dest, name or Path(file.filename).stem, file.filename, target_column.strip() or "Class", user)
    return ds_out(d, full=True)


@router.get("")
def list_datasets(_: User = Depends(get_current_user), s: Session = Depends(get_session)):
    return [ds_out(d) for d in s.query(Dataset).order_by(Dataset.id.desc())]


@router.get("/{dataset_id}")
def get_dataset(dataset_id: int, _: User = Depends(get_current_user), s: Session = Depends(get_session)):
    d = s.get(Dataset, dataset_id)
    if not d:
        raise HTTPException(404, "Dataset no encontrado")
    return ds_out(d, full=True)


@router.get("/{dataset_id}/sample")
def dataset_sample(dataset_id: int, n: int = Query(5, ge=1, le=1000), fraud_only: bool = False,
                   _: User = Depends(get_current_user), s: Session = Depends(get_session)):
    """Filas de ejemplo (sin etiqueta) para probar la API de puntuación desde el front."""
    d = s.get(Dataset, dataset_id)
    if not d:
        raise HTTPException(404, "Dataset no encontrado")
    df = pd.read_csv(d.file_path)
    if fraud_only:
        df = df[df[d.target_column] == 1]
    df = df.sample(min(n, len(df)), random_state=None)
    return {"rows": df.drop(columns=[d.target_column]).to_dict(orient="records"),
            "labels": df[d.target_column].astype(int).tolist()}


@router.post("/{dataset_id}/augment-with-feedback", status_code=201)
def augment_with_feedback(dataset_id: int, user: User = Depends(require_roles(*CAN_TRAIN)),
                          s: Session = Depends(get_session)):
    """Crea un dataset nuevo = dataset base + transacciones etiquetadas (lotes y resoluciones
    del analista). Base para el reentrenamiento controlado (RF-10)."""
    base = s.get(Dataset, dataset_id)
    if not base:
        raise HTTPException(404, "Dataset no encontrado")
    df = pd.read_csv(base.file_path)
    labeled = s.query(Transaction).filter(Transaction.label.isnot(None)).all()
    if not labeled:
        raise HTTPException(409, "No hay transacciones etiquetadas para incorporar.")
    fb = pd.DataFrame([t.payload | {base.target_column: t.label} for t in labeled])
    fb = fb[[c for c in df.columns if c in fb.columns]]
    out = pd.concat([df, fb], ignore_index=True)
    dest = settings.UPLOAD_DIR / f"{uuid.uuid4().hex}.csv"
    out.to_csv(dest, index=False)
    d = _register(s, dest, f"{base.name} + retroalimentación ({len(fb)})", dest.name, base.target_column, user,
                  parent_id=base.id)
    return ds_out(d, full=True)


# ---------------------------------------------------------------- análisis previo (antes de entrenar)
import json  # noqa: E402
import re  # noqa: E402

from pydantic import BaseModel  # noqa: E402

from fraudcore.precheck import analyze  # noqa: E402

ANALYSIS_DIR = settings.UPLOAD_DIR / "analysis"
ANALYSIS_DIR.mkdir(parents=True, exist_ok=True)
_TOKEN = re.compile(r"^[0-9a-f]{32}$")


def _analysis_paths(token: str) -> tuple[Path, Path]:
    if not _TOKEN.match(token):
        raise HTTPException(400, "Identificador de análisis inválido")
    return ANALYSIS_DIR / f"{token}.csv", ANALYSIS_DIR / f"{token}.json"


def _purge_old_analyses(max_age_hours: float = 24) -> None:
    """Elimina archivos analizados que no se convirtieron en dataset dentro del plazo."""
    import time as _t
    limit = _t.time() - max_age_hours * 3600
    for f in ANALYSIS_DIR.glob("*"):
        try:
            if f.stat().st_mtime < limit:
                f.unlink()
        except OSError:
            pass


@router.post("/analyze")
def analyze_upload(file: UploadFile = File(...), target_column: str = Form(""), benchmark: bool = Form(True),
                   user: User = Depends(require_roles(*CAN_TRAIN))):
    """Analiza un CSV ANTES de cargarlo: objetivo, fugas, identificadores, tiempo, calidad, desbalance, prueba rápida
    de modelos y modelos recomendados. El archivo queda en espera hasta crear el dataset (limpio o no)."""
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(422, "Sólo se aceptan archivos .csv")
    _purge_old_analyses()
    token = uuid.uuid4().hex
    csv_path, json_path = _analysis_paths(token)
    with csv_path.open("wb") as f:
        shutil.copyfileobj(file.file, f, length=1024 * 1024)
    try:
        df = pd.read_csv(csv_path)
    except Exception as e:
        csv_path.unlink(missing_ok=True)
        raise HTTPException(422, f"No se pudo leer el CSV: {e}")
    report = analyze(df, target=target_column.strip() or None, benchmark=benchmark)
    report |= {"token": token, "filename": file.filename}
    json_path.write_text(json.dumps(report, ensure_ascii=False, default=str), encoding="utf-8")
    return report


@router.get("/analysis/{token}")
def get_analysis(token: str, _: User = Depends(require_roles(*CAN_TRAIN))):
    _, json_path = _analysis_paths(token)
    if not json_path.exists():
        raise HTTPException(404, "Análisis no encontrado o ya utilizado")
    return json.loads(json_path.read_text(encoding="utf-8"))


class FromAnalysisIn(BaseModel):
    token: str
    name: str = ""
    target_column: str
    drop_columns: list[str] = []


@router.post("/from-analysis", status_code=201)
def create_from_analysis(data: FromAnalysisIn, user: User = Depends(require_roles(*CAN_TRAIN)),
                         s: Session = Depends(get_session)):
    """Crea el dataset a partir de un archivo analizado, eliminando las columnas indicadas (versión limpia)."""
    csv_path, json_path = _analysis_paths(data.token)
    if not csv_path.exists():
        raise HTTPException(404, "Análisis no encontrado o ya utilizado")
    report = json.loads(json_path.read_text(encoding="utf-8")) if json_path.exists() else {}
    df = pd.read_csv(csv_path)
    if data.target_column in data.drop_columns:
        raise HTTPException(422, "No puede eliminar la columna objetivo")
    missing = [c for c in data.drop_columns if c not in df.columns]
    if missing:
        raise HTTPException(422, f"Columnas inexistentes: {', '.join(missing)}")
    df = df.drop(columns=data.drop_columns)
    dest = settings.UPLOAD_DIR / f"{uuid.uuid4().hex}.csv"
    df.to_csv(dest, index=False)
    name = data.name or Path(report.get("filename", "dataset")).stem + (" (limpio)" if data.drop_columns else "")
    d = _register(s, dest, name, report.get("filename", dest.name), data.target_column, user)
    write_audit(s, user.email, "dataset_from_analysis", "dataset", d.id,
                {"dropped_columns": data.drop_columns, "verdict": report.get("verdict"),
                 "findings": [f"{f['severity']}:{f['column']}:{f['kind']}" for f in report.get("findings", [])]})
    s.commit()
    csv_path.unlink(missing_ok=True)
    json_path.unlink(missing_ok=True)
    return ds_out(d, full=True)


@router.get("/{dataset_id}/analysis")
def analyze_dataset(dataset_id: int, benchmark: bool = True, _: User = Depends(require_roles(*CAN_TRAIN)),
                    s: Session = Depends(get_session)):
    """Análisis previo de un dataset ya cargado (por ejemplo, antes de reentrenar)."""
    d = s.get(Dataset, dataset_id)
    if not d:
        raise HTTPException(404, "Dataset no encontrado")
    report = analyze(pd.read_csv(d.file_path), target=d.target_column, benchmark=benchmark)
    return report | {"dataset_id": d.id, "filename": d.name}
