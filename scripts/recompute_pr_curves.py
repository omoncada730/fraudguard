"""Recalcula la curva precisión–exhaustividad guardada en el reporte de cada modelo entrenado,
reconstruyendo la misma partición de prueba (misma semilla y proporciones). Mantenimiento único
tras corregir el muestreo de la curva en fraudcore.evaluation.pr_curve.

Uso: python scripts/recompute_pr_curves.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402
from sklearn.model_selection import train_test_split  # noqa: E402

from backend.app.db import SessionLocal  # noqa: E402
from backend.app.models_db import Dataset, TrainedModel  # noqa: E402
from fraudcore.evaluation import pr_curve  # noqa: E402
from fraudcore.preprocessing import add_derived_features, clean  # noqa: E402
from fraudcore.scoring import load_artifact  # noqa: E402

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
        _, X_test, _, y_test = train_test_split(X, y, test_size=cfg["test_size"], stratify=y,
                                                random_state=cfg["seed"])
        proba = art["model"].predict_proba(art["preprocessor"].transform(X_test))[:, 1]
        rep = dict(m.report)
        rep["pr_curve"] = pr_curve(y_test, proba)
        m.report = rep
        print(f"modelo {m.id} {m.version}: curva PR recalculada ({len(y_test)} filas de prueba)")
    s.commit()
