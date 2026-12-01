"""Mantenimiento único: recalcula la distribución de probabilidades de referencia para deriva de los
modelos ya entrenados usando el conjunto de VALIDACIÓN (fuera de muestra) en vez del de entrenamiento.
Reconstruye la misma partición (semilla y proporciones del modelo) y vuelve a guardar el artefacto.

Uso: python scripts/fix_drift_reference.py   (detenga o reinicie la API después, para recargar modelos)
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.model_selection import train_test_split  # noqa: E402

from backend.app.db import SessionLocal  # noqa: E402
from backend.app.models_db import Dataset, TrainedModel  # noqa: E402
from fraudcore.drift import _edges, _props  # noqa: E402
from fraudcore.preprocessing import add_derived_features, clean  # noqa: E402
from fraudcore.scoring import load_artifact, save_artifact  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

with SessionLocal() as s:
    cache: dict[int, pd.DataFrame] = {}
    for m in s.query(TrainedModel).order_by(TrainedModel.id):
        art = load_artifact(m.artifact_path)
        cfg = art["config"]
        ds = s.get(Dataset, m.dataset_id)
        if ds.id not in cache:
            cache[ds.id] = pd.read_csv(ds.file_path)
        d, _ = clean(cache[ds.id], cfg["target"])
        d = add_derived_features(d)
        X, y = d[art["features"]], d[cfg["target"]].astype(int)
        X_tmp, _, y_tmp, _ = train_test_split(X, y, test_size=cfg["test_size"], stratify=y, random_state=cfg["seed"])
        val_rel = cfg["val_size"] / (1 - cfg["test_size"])
        _, X_val, _, _ = train_test_split(X_tmp, y_tmp, test_size=val_rel, stratify=y_tmp, random_state=cfg["seed"])
        p_val = art["model"].predict_proba(art["preprocessor"].transform(X_val))[:, 1]
        edges = _edges(np.asarray(p_val, float))
        art["drift_reference"]["proba"] = {"edges": edges, "props": _props(np.asarray(p_val, float), edges).tolist()}
        save_artifact(art, m.artifact_path)
        print(f"modelo {m.id:3d} {m.version:24} referencia de probabilidades recalculada con {len(X_val):,} filas de validación")
