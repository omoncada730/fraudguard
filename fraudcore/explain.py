"""M4 · Explicabilidad con SHAP (OE4, RF-05; Raufi et al., 2024).

Las contribuciones se calculan sobre las variables preprocesadas, pero se reportan junto al
valor ORIGINAL de cada variable para que el analista pueda interpretarlas. La explicación
indica qué variables empujaron la puntuación; no prueba causalidad.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


class Explainer:
    def __init__(self, artifact: dict):
        self.artifact = artifact
        self.kind = artifact["explainer"]
        self.model = artifact["model"]
        self._exp = None

    def _background(self) -> pd.DataFrame:
        return self.artifact["shap_background"]

    def _init(self):
        if self._exp is not None or self.kind == "xgboost":
            return
        import shap
        if self.kind == "tree":
            self._exp = shap.TreeExplainer(self.model)
        elif self.kind == "tree_anomaly":
            self._exp = shap.TreeExplainer(self.model.model)
        elif self.kind == "linear":
            self._exp = shap.LinearExplainer(self.model, self._background().iloc[:100])
        else:
            bg = self._background().iloc[:50]
            f = lambda X: self.model.predict_proba(pd.DataFrame(X, columns=bg.columns))[:, 1]
            self._exp = shap.KernelExplainer(f, shap.kmeans(bg, 10) if len(bg) > 10 else bg)

    def shap_values(self, Xt: pd.DataFrame) -> np.ndarray:
        """Matriz (n, n_features) con la contribución de cada variable hacia 'fraude'."""
        if self.kind == "xgboost":
            import xgboost as xgb
            contrib = self.model.get_booster().predict(xgb.DMatrix(Xt), pred_contribs=True)
            return np.asarray(contrib)[:, :-1]  # última columna = sesgo
        self._init()
        if self.kind == "kernel":
            vals = self._exp.shap_values(Xt, nsamples=100, silent=True)
        else:
            vals = self._exp.shap_values(Xt)
        if isinstance(vals, list):
            vals = vals[1] if len(vals) > 1 else vals[0]
        vals = np.asarray(vals)
        if vals.ndim == 3:
            vals = vals[:, :, 1]
        if self.kind == "tree_anomaly":
            vals = -vals  # decision_function alto = normal; invertimos para "hacia anomalía"
        return vals

    def top_contributions(self, Xt: pd.DataFrame, X_raw: pd.DataFrame, k: int = 5) -> list[list[dict]]:
        vals = self.shap_values(Xt)
        cols = list(Xt.columns)
        out = []
        for i in range(len(Xt)):
            order = np.argsort(-np.abs(vals[i]))[:k]
            row = []
            for j in order:
                feat = cols[j]
                raw = X_raw.iloc[i][feat] if feat in X_raw.columns else None
                row.append({"feature": feat, "value": None if raw is None or pd.isna(raw) else round(float(raw), 4),
                            "shap": round(float(vals[i, j]), 5),
                            "direction": "aumenta riesgo" if vals[i, j] > 0 else "reduce riesgo"})
            out.append(row)
        return out


def global_importance(explainer: Explainer, Xt_sample: pd.DataFrame, k: int = 15) -> list[dict]:
    vals = explainer.shap_values(Xt_sample)
    mean_abs = np.abs(vals).mean(axis=0)
    order = np.argsort(-mean_abs)[:k]
    return [{"feature": Xt_sample.columns[j], "mean_abs_shap": round(float(mean_abs[j]), 5)} for j in order]
