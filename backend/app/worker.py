"""Worker de entrenamiento: consume la cola `training_jobs` en SQLite.

Uso:  python -m backend.app.worker          (bucle continuo)
      python -m backend.app.worker --once   (procesa un trabajo y termina)
"""
from __future__ import annotations

import argparse
import logging
import time
import traceback

import pandas as pd
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from fraudcore.scoring import save_artifact
from fraudcore.training import TrainConfig, train

from .audit import write_audit
from .config import settings
from .db import SessionLocal, init_db
from .models_db import TrainedModel, TrainingJob
from .services import utcnow

log = logging.getLogger("fraudguard.worker")


def claim_job() -> int | None:
    """Toma atómicamente el trabajo en cola más antiguo (UPDATE ... RETURNING)."""
    with SessionLocal() as s:
        row = s.execute(text(
            "UPDATE training_jobs SET status='running', started_at=:now, progress=1 "
            "WHERE id = (SELECT id FROM training_jobs WHERE status='queued' ORDER BY id LIMIT 1) "
            "AND status='queued' RETURNING id"), {"now": utcnow().strftime("%Y-%m-%d %H:%M:%S.%f")}).first()
        s.commit()
        return row[0] if row else None


def _progress(job_id: int):
    def cb(pct: int, msg: str):
        log.info("job %s %s%% %s", job_id, pct, msg)
        try:
            with SessionLocal() as s:
                j = s.get(TrainingJob, job_id)
                j.progress = pct
                j.log = (j.log or "") + f"[{time.strftime('%H:%M:%S')}] {pct:3d}% {msg}\n"
                s.commit()
        except OperationalError as e:  # BD ocupada: el progreso es informativo, el entrenamiento continúa
            log.warning("no se pudo registrar el progreso del job %s: %s", job_id, e.orig)
    return cb


def run_job(job_id: int) -> None:
    with SessionLocal() as s:
        j = s.get(TrainingJob, job_id)
        ds, cfg = j.dataset, j.config
        ds_path, target = ds.file_path, ds.target_column
        tc = TrainConfig(algorithm=cfg.algorithm, params=cfg.params, resampling=cfg.resampling, seed=cfg.seed,
                         test_size=cfg.test_size, val_size=cfg.val_size, threshold_strategy=cfg.threshold_strategy,
                         target_recall=cfg.target_recall, target=target)
        cfg_name, cfg_id, ds_id = cfg.name, cfg.id, ds.id
    cb = _progress(job_id)
    try:
        cb(2, f"Cargando dataset #{ds_id}")
        df = pd.read_csv(ds_path)
        result = train(df, tc, cb)
        with SessionLocal() as s:
            n = s.query(TrainedModel).filter(TrainedModel.config_id == cfg_id).count() + 1
            version = f"{cfg_name}-v{n}"
            path = settings.ARTIFACT_DIR / f"model_job{job_id}_{tc.algorithm}_v{n}.joblib"
            save_artifact(result["artifact"], str(path))
            rep = result["report"]
            m = TrainedModel(job_id=job_id, dataset_id=ds_id, config_id=cfg_id, version=version,
                             algorithm=tc.algorithm, artifact_path=str(path), threshold=rep["threshold"],
                             metrics=rep["metrics"], report=rep)
            s.add(m)
            j = s.get(TrainingJob, job_id)
            j.status, j.progress, j.finished_at = "done", 100, utcnow()
            s.flush()
            write_audit(s, "worker", "model_trained", "trained_model", m.id,
                        {"version": version, "job_id": job_id, "dataset_id": ds_id, "config": rep["config"],
                         "metrics_test": rep["metrics"]["test"], "artifact": path.name, "split": rep["split"]})
            s.commit()
    except Exception as e:
        log.exception("job %s falló", job_id)
        with SessionLocal() as s:
            j = s.get(TrainingJob, job_id)
            j.status, j.error, j.finished_at = "failed", f"{e}", utcnow()
            j.log = (j.log or "") + "ERROR: " + traceback.format_exc(limit=3)
            write_audit(s, "worker", "training_failed", "training_job", job_id, {"error": str(e)})
            s.commit()


def process_one() -> bool:
    job_id = claim_job()
    if job_id is None:
        return False
    run_job(job_id)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    _retry(init_db, "inicializar la base de datos")

    def requeue():  # trabajos que quedaron 'running' por un corte del worker vuelven a la cola
        with SessionLocal() as s:
            s.execute(text("UPDATE training_jobs SET status='queued', progress=0 WHERE status='running'"))
            s.commit()
    _retry(requeue, "reencolar trabajos interrumpidos")
    log.info("Worker iniciado; esperando trabajos…")
    while True:
        try:
            did = process_one()
        except OperationalError as e:
            # Otro proceso (p. ej. la API guardando un lote grande) tiene la BD ocupada: se reintenta luego.
            log.warning("base de datos ocupada, se reintentará: %s", e.orig)
            did = False
        if a.once:
            break
        if not did:
            time.sleep(settings.WORKER_POLL_SECONDS)


def _retry(fn, what: str, attempts: int = 20, wait: float = 3.0):
    for n in range(1, attempts + 1):
        try:
            return fn()
        except OperationalError as e:
            log.warning("no se pudo %s (intento %d/%d): %s", what, n, attempts, e.orig)
            time.sleep(wait)
    raise RuntimeError(f"No se pudo {what} tras {attempts} intentos")


if __name__ == "__main__":
    main()
