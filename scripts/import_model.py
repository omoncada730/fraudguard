"""Importa un modelo entrenado incluido en el repositorio (carpeta models/) y lo deja activo.

Permite usar FraudGuard recién clonado sin volver a entrenar. Verifica el SHA-256 del artefacto
antes de cargarlo (los .joblib son pickles: solo deben importarse archivos de origen confiable),
lo registra con su ficha (métricas, configuración y dataset de origen) y lo promueve, dejando
la operación en la bitácora de auditoría.

Uso:
  python scripts/import_model.py models/hb2-d1-xgb-hibrido-recall85-v1.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.audit import write_audit  # noqa: E402
from backend.app.config import settings  # noqa: E402
from backend.app.db import SessionLocal, init_db  # noqa: E402
from backend.app.models_db import Dataset, ModelConfig, TrainedModel, TrainingJob  # noqa: E402

ACTOR = "import_model"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("card", help="ficha JSON del modelo (models/<versión>.json)")
    ap.add_argument("--no-activate", action="store_true", help="registrar sin dejarlo activo")
    a = ap.parse_args()

    card_path = Path(a.card).resolve()
    card = json.loads(card_path.read_text(encoding="utf-8"))
    artifact = card_path.with_name(card["artifact"]["file"])
    if not artifact.exists():
        print(f"No se encontró el artefacto {artifact}")
        return 1
    digest = sha256(artifact)
    if digest != card["artifact"]["sha256"]:
        print("El SHA-256 del artefacto no coincide con la ficha: no se importa.")
        return 1

    from fraudcore.scoring import Scorer, load_artifact  # carga después de verificar el hash
    art = load_artifact(str(artifact))
    Scorer(art)  # comprueba que el artefacto sea utilizable

    init_db()
    s = SessionLocal()
    try:
        if s.query(TrainedModel).filter_by(version=card["version"]).first():
            print(f"El modelo {card['version']} ya está registrado.")
            return 0
        dest = Path(settings.ARTIFACT_DIR) / f"imported_{card['version']}.joblib"
        shutil.copyfile(artifact, dest)

        d = card["dataset"]
        ds = Dataset(name=f"{d['name']} (referencia, no incluido)", file_path="", original_filename=d["file"],
                     target_column=d.get("target", "Class"), rows=d["rows"], n_fraud=d["n_fraud"],
                     fraud_rate=d["fraud_rate"], sha256=d["sha256"], profile={"imported": True})
        s.add(ds)
        s.flush()
        c = card["config"]
        cfg = ModelConfig(name=card["version"].rsplit("-v", 1)[0], algorithm=card["algorithm"], params=c["params"],
                          resampling=c["resampling"], seed=c["seed"], test_size=c["test_size"],
                          val_size=c["val_size"], threshold_strategy=c["threshold_strategy"],
                          target_recall=c["target_recall"])
        s.add(cfg)
        s.flush()
        now = datetime.now(timezone.utc)
        job = TrainingJob(dataset_id=ds.id, config_id=cfg.id, status="done", progress=100,
                          log=f"Modelo importado desde {card_path.name} (SHA-256 verificado)", started_at=now,
                          finished_at=now)
        s.add(job)
        s.flush()
        m = TrainedModel(job_id=job.id, dataset_id=ds.id, config_id=cfg.id, version=card["version"],
                         algorithm=card["algorithm"], artifact_path=str(dest), threshold=card["threshold"],
                         metrics=card["metrics"], report=card.get("report", {}))
        s.add(m)
        s.flush()
        if not a.no_activate:
            for prev in s.query(TrainedModel).filter(TrainedModel.is_active.is_(True)).all():
                prev.is_active = False
            m.is_active, m.promoted_at = True, now
        write_audit(s, ACTOR, "model_imported", "trained_model", m.id,
                    {"version": card["version"], "sha256": digest, "activated": not a.no_activate})
        s.commit()
        print(f"Modelo {card['version']} importado (id {m.id})" + ("" if a.no_activate else " y activo."))
        return 0
    finally:
        s.close()


if __name__ == "__main__":
    sys.exit(main())
