"""Catálogo de modelos del OE3: aquí se DEFINEN los modelos que pueden entrenarse.

Cada entrada declara familia, hiperparámetros (con tipo, para que el front genere el
formulario) y el tipo de explicador SHAP adecuado. Para agregar un modelo nuevo basta
con registrar una entrada y una función constructora.
"""
from __future__ import annotations

import math
from typing import Any, Callable

import numpy as np


class AnomalyDetector:
    """Envuelve un detector de anomalías no supervisado y expone predict_proba en [0, 1].

    El puntaje de anomalía (-decision_function) se normaliza con los percentiles del
    entrenamiento, de modo que el umbral pueda seleccionarse en validación igual que en
    los modelos supervisados.
    """

    def __init__(self, model):
        self.model = model
        self.lo_ = 0.0
        self.hi_ = 1.0

    def fit(self, X, y=None):
        # El detector aprende la "normalidad" con transacciones legítimas cuando hay etiqueta.
        Xfit = X[np.asarray(y) == 0] if y is not None else X
        self.model.fit(Xfit)
        s = -self.model.decision_function(X)
        self.lo_, self.hi_ = float(np.percentile(s, 1)), float(np.percentile(s, 99.9))
        self.classes_ = np.array([0, 1])
        return self

    def anomaly_score(self, X):
        return -self.model.decision_function(X)

    def predict_proba(self, X):
        s = self.anomaly_score(X)
        p = np.clip((s - self.lo_) / max(self.hi_ - self.lo_, 1e-9), 0, 1)
        return np.column_stack([1 - p, p])


def _p(type_: str, default: Any, help_: str = "", choices: list | None = None, min_=None, max_=None) -> dict:
    d = {"type": type_, "default": default, "help": help_}
    if choices is not None:
        d["choices"] = choices
    if min_ is not None:
        d["min"] = min_
    if max_ is not None:
        d["max"] = max_
    return d


CATALOG: dict[str, dict] = {
    "logistic_regression": {
        "label": "Regresión logística",
        "family": "supervisado · lineal",
        "description": "Línea base interpretable y de bajo costo (Alfaiz y Fati, 2022).",
        "explainer": "linear",
        "online": True,
        "params": {
            "C": _p("float", 1.0, "Inverso de la regularización", min_=1e-4),
            "max_iter": _p("int", 2000, "Iteraciones máximas", min_=100),
            "class_weight": _p("choice", "balanced", "Pesos por clase", ["none", "balanced"]),
        },
    },
    "decision_tree": {
        "label": "Árbol de decisión",
        "family": "supervisado · árbol",
        "description": "Modelo de reglas aprendidas, fácil de interpretar.",
        "explainer": "tree",
        "online": True,
        "params": {
            "max_depth": _p("int", 8, "Profundidad máxima", min_=1),
            "min_samples_leaf": _p("int", 20, "Mínimo de muestras por hoja", min_=1),
            "class_weight": _p("choice", "balanced", "Pesos por clase", ["none", "balanced"]),
        },
    },
    "random_forest": {
        "label": "Random Forest",
        "family": "supervisado · ensamble de árboles",
        "description": "Ensamble robusto con buen equilibrio precisión/exhaustividad.",
        "explainer": "tree",
        "online": True,
        "params": {
            "n_estimators": _p("int", 200, "Número de árboles", min_=10),
            "max_depth": _p("int", 12, "Profundidad máxima (0 = sin límite)", min_=0),
            "min_samples_leaf": _p("int", 2, "Mínimo de muestras por hoja", min_=1),
            "class_weight": _p("choice", "balanced_subsample", "Pesos por clase", ["none", "balanced", "balanced_subsample"]),
        },
    },
    "xgboost": {
        "label": "XGBoost",
        "family": "supervisado · árboles potenciados",
        "description": "Gradient boosting; candidato principal para la ruta en línea.",
        "explainer": "xgboost",
        "online": True,
        "params": {
            "n_estimators": _p("int", 300, "Número de árboles", min_=10),
            "max_depth": _p("int", 5, "Profundidad máxima", min_=1),
            "learning_rate": _p("float", 0.1, "Tasa de aprendizaje", min_=0.001, max_=1),
            "subsample": _p("float", 0.9, "Fracción de filas por árbol", min_=0.1, max_=1),
            "colsample_bytree": _p("float", 0.9, "Fracción de columnas por árbol", min_=0.1, max_=1),
            "scale_pos_weight": _p("float", 0.0, "Peso de la clase fraude (0 = automático según desbalance)", min_=0),
        },
    },
    "isolation_forest": {
        "label": "Isolation Forest",
        "family": "no supervisado · detección de anomalías",
        "description": "Aprende el comportamiento normal y puntúa desviaciones; útil ante fraudes nuevos.",
        "explainer": "tree_anomaly",
        "online": True,
        "params": {
            "n_estimators": _p("int", 200, "Número de árboles", min_=10),
            "max_samples": _p("int", 512, "Muestras por árbol", min_=16),
        },
    },
    "mlp": {
        "label": "Red neuronal (MLP)",
        "family": "aprendizaje profundo · experimental",
        "description": "Perceptrón multicapa; evaluación experimental por su mayor costo y opacidad (Ileberi y Sun, 2024).",
        "explainer": "kernel",
        "online": False,
        "params": {
            "hidden_layers": _p("str", "64,32", "Neuronas por capa, separadas por coma"),
            "alpha": _p("float", 1e-4, "Regularización L2", min_=0),
            "learning_rate_init": _p("float", 1e-3, "Tasa de aprendizaje", min_=1e-5),
            "max_iter": _p("int", 50, "Épocas máximas", min_=5),
        },
    },
}


def coerce_params(algorithm: str, params: dict | None) -> dict:
    """Completa con valores por defecto y convierte tipos según el catálogo."""
    if algorithm not in CATALOG:
        raise ValueError(f"Algoritmo desconocido: {algorithm}")
    spec = CATALOG[algorithm]["params"]
    params = params or {}
    out = {}
    for name, p in spec.items():
        v = params.get(name, p["default"])
        if v in (None, ""):
            v = p["default"]
        if p["type"] in ("int", "float"):
            try:
                f = float(v)
            except (TypeError, ValueError):
                raise ValueError(f"{name} debe ser numérico: {v!r}")
            if not math.isfinite(f):
                raise ValueError(f"{name} debe ser un número finito")
            v = int(f) if p["type"] == "int" else f
        elif p["type"] == "choice":
            v = str(v)
            if v not in p["choices"]:
                raise ValueError(f"Valor inválido para {name}: {v}")
        else:
            v = str(v)
        if "min" in p and isinstance(v, (int, float)) and v < p["min"]:
            raise ValueError(f"{name} debe ser ≥ {p['min']}")
        if "max" in p and isinstance(v, (int, float)) and v > p["max"]:
            raise ValueError(f"{name} debe ser ≤ {p['max']}")
        out[name] = v
    return out


def _cw(v: str):
    return None if v == "none" else v


def build_model(algorithm: str, params: dict, seed: int, pos_weight_hint: float = 1.0):
    p = coerce_params(algorithm, params)
    builders: dict[str, Callable] = {
        "logistic_regression": lambda: __import__("sklearn.linear_model", fromlist=["x"]).LogisticRegression(
            C=p["C"], max_iter=p["max_iter"], class_weight=_cw(p["class_weight"]), random_state=seed),
        "decision_tree": lambda: __import__("sklearn.tree", fromlist=["x"]).DecisionTreeClassifier(
            max_depth=p["max_depth"], min_samples_leaf=p["min_samples_leaf"],
            class_weight=_cw(p["class_weight"]), random_state=seed),
        "random_forest": lambda: __import__("sklearn.ensemble", fromlist=["x"]).RandomForestClassifier(
            n_estimators=p["n_estimators"], max_depth=p["max_depth"] or None,
            min_samples_leaf=p["min_samples_leaf"], class_weight=_cw(p["class_weight"]),
            n_jobs=-1, random_state=seed),
        "xgboost": lambda: __import__("xgboost").XGBClassifier(
            n_estimators=p["n_estimators"], max_depth=p["max_depth"], learning_rate=p["learning_rate"],
            subsample=p["subsample"], colsample_bytree=p["colsample_bytree"],
            scale_pos_weight=p["scale_pos_weight"] or pos_weight_hint, eval_metric="aucpr",
            tree_method="hist", n_jobs=-1, random_state=seed),
        "isolation_forest": lambda: AnomalyDetector(__import__("sklearn.ensemble", fromlist=["x"]).IsolationForest(
            n_estimators=p["n_estimators"], max_samples=p["max_samples"], n_jobs=-1, random_state=seed)),
        "mlp": lambda: __import__("sklearn.neural_network", fromlist=["x"]).MLPClassifier(
            hidden_layer_sizes=tuple(int(x) for x in p["hidden_layers"].split(",") if x.strip()),
            alpha=p["alpha"], learning_rate_init=p["learning_rate_init"], max_iter=p["max_iter"],
            early_stopping=True, random_state=seed),
    }
    return builders[algorithm]()


def public_catalog() -> dict:
    from .resampling import STRATEGIES
    return {"models": CATALOG, "resampling": STRATEGIES,
            "threshold_strategies": {"f1": "Maximizar F1 en validación",
                                     "recall": "Menor falsos positivos con exhaustividad ≥ objetivo"}}
