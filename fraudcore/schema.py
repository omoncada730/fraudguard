"""Validación del esquema de entrada (RF-01, módulo M1/M2)."""
from __future__ import annotations

import pandas as pd

DEFAULT_TARGET = "Class"
# Esquema de referencia: dataset Worldline & ML Group–ULB (Time, V1..V28, Amount, Class)
REFERENCE_FEATURES = ["Time"] + [f"V{i}" for i in range(1, 29)] + ["Amount"]
# Columnas que nunca se usan como variables (identificadores directos, RNF-05)
EXCLUDED_COLUMNS = {"id", "transaction_id", "external_id", "customer_id", "card_number", "rut", "name"}


class SchemaError(ValueError):
    pass


def feature_columns(df: pd.DataFrame, target: str = DEFAULT_TARGET) -> list[str]:
    """Columnas numéricas utilizables como variables (excluye la etiqueta e identificadores)."""
    cols = []
    for c in df.columns:
        if c == target or c.lower() in EXCLUDED_COLUMNS:
            continue
        if pd.api.types.is_numeric_dtype(df[c]):
            cols.append(c)
    return cols


def validate_training_frame(df: pd.DataFrame, target: str = DEFAULT_TARGET) -> list[str]:
    """Devuelve lista de errores (vacía si el dataset es apto para entrenar)."""
    errors: list[str] = []
    if df.empty:
        return ["El archivo no contiene filas."]
    if target not in df.columns:
        errors.append(f"No se encontró la columna objetivo '{target}'.")
    else:
        y = df[target].dropna()
        values = set(pd.unique(y))
        if not values.issubset({0, 1, 0.0, 1.0, True, False}):
            errors.append(f"La columna '{target}' debe ser binaria (0 = legítima, 1 = fraude). Valores: {sorted(map(str, values))[:10]}")
        elif len(values) < 2:
            errors.append(f"La columna '{target}' tiene una sola clase; se necesitan ejemplos de fraude y legítimos.")
        elif int((y == 1).sum()) < 10:
            errors.append("Se requieren al menos 10 transacciones fraudulentas para un split estratificado.")
    feats = feature_columns(df, target)
    if not feats:
        errors.append("No hay columnas numéricas utilizables como variables.")
    return errors


def validate_scoring_frame(df: pd.DataFrame, features: list[str]) -> list[str]:
    missing = [f for f in features if f not in df.columns]
    if missing:
        return [f"Faltan columnas requeridas por el modelo: {', '.join(missing[:15])}{'…' if len(missing) > 15 else ''}"]
    bad = [f for f in features if not pd.api.types.is_numeric_dtype(df[f])]
    if bad:
        return [f"Columnas no numéricas: {', '.join(bad[:15])}"]
    # Los modelos trabajan en float32: valores infinitos o mayores a ~3,4e38 no son representables (QA-06).
    import numpy as np
    vals = df[features].astype("float64").to_numpy()
    out = np.isinf(vals) | (np.abs(np.nan_to_num(vals)) > np.finfo(np.float32).max)
    if out.any():
        cols = [features[j] for j in sorted(set(np.where(out)[1]))]
        return [f"Valores infinitos o fuera de rango en: {', '.join(cols[:15])}"]
    return []


def profile(df: pd.DataFrame, target: str = DEFAULT_TARGET) -> dict:
    """Perfil del dataset para el front: tamaño, desbalance, nulos, distribución de monto."""
    import numpy as np

    out: dict = {
        "rows": int(len(df)),
        "columns": list(map(str, df.columns)),
        "n_features": len(feature_columns(df, target)),
        "nulls": {c: int(n) for c, n in df.isna().sum().items() if n > 0},
        "duplicates": int(df.duplicated().sum()),
    }
    if target in df.columns:
        n_fraud = int((df[target] == 1).sum())
        out.update(n_fraud=n_fraud, n_legit=int(len(df) - n_fraud),
                   fraud_rate=float(n_fraud / max(len(df), 1)))
    if "Amount" in df.columns:
        amt = df["Amount"].astype(float)
        edges = [0, 1, 5, 10, 25, 50, 100, 250, 500, 1000, 2500, float(max(amt.max(), 2500)) + 1]
        hist = {"edges": edges[:-1]}
        if target in df.columns:
            for label, mask in (("legit", df[target] == 0), ("fraud", df[target] == 1)):
                counts, _ = np.histogram(amt[mask], bins=edges)
                hist[label] = (counts / max(counts.sum(), 1)).round(4).tolist()
        out["amount_hist"] = hist
        out["amount_stats"] = {k: float(v) for k, v in amt.describe().items()}
    return out
