"""M3 · Motor de puntuación: interfaz común probabilidad + clase para cualquier modelo."""
from __future__ import annotations

import joblib
import numpy as np
import pandas as pd

from .explain import Explainer
from .preprocessing import add_derived_features
from .schema import SchemaError, validate_scoring_frame


def save_artifact(artifact: dict, path: str) -> None:
    joblib.dump(artifact, path, compress=3)


def load_artifact(path: str) -> dict:
    return joblib.load(path)


class Scorer:
    def __init__(self, artifact: dict):
        self.artifact = artifact
        self.threshold = float(artifact["threshold"])
        self.features = artifact["features"]
        self.base_features = artifact["base_features"]
        self.explainer = Explainer(artifact)

    def prepare(self, df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
        errors = validate_scoring_frame(df, self.base_features)
        if errors:
            raise SchemaError("; ".join(errors))
        raw = add_derived_features(df[self.base_features + [c for c in ("customer_id",) if c in df.columns]])
        raw = raw.replace([np.inf, -np.inf], np.nan)
        X_raw = raw[self.features]
        return X_raw, self.artifact["preprocessor"].transform(X_raw)

    def score(self, df: pd.DataFrame, explain: bool | str = "alerts", k: int = 5) -> dict:
        """explain: True (todas), 'alerts' (sólo sobre el umbral) o False."""
        X_raw, Xt = self.prepare(df)
        proba = self.artifact["model"].predict_proba(Xt)[:, 1]
        pred = (proba >= self.threshold).astype(int)
        explanations: list = [None] * len(df)
        if explain:
            idx = np.arange(len(df)) if explain is True else np.where(pred == 1)[0]
            if len(idx):
                tops = self.explainer.top_contributions(Xt.iloc[idx], X_raw.iloc[idx], k=k)
                for i, t in zip(idx, tops):
                    explanations[i] = t
        return {"proba": proba, "pred": pred, "explanations": explanations, "X_raw": X_raw, "Xt": Xt}

    def explain_rows(self, result: dict, idx, k: int = 5) -> None:
        """Agrega explicaciones a filas concretas de un resultado ya puntuado."""
        idx = list(idx)
        if not idx:
            return
        tops = self.explainer.top_contributions(result["Xt"].iloc[idx], result["X_raw"].iloc[idx], k=k)
        for i, t in zip(idx, tops):
            result["explanations"][i] = t


def priority_level(p: float) -> str:
    return "crítica" if p >= 0.9 else "alta" if p >= 0.7 else "media" if p >= 0.5 else "baja"
