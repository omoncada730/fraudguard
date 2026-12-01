"""M2 · Preparación de datos: limpieza, normalización e ingeniería de características.

La misma función `add_derived_features` se usa en entrenamiento e inferencia, para que
la ruta en línea calcule exactamente las mismas variables. El remuestreo NO vive aquí:
se aplica sólo al subconjunto de entrenamiento (ver resampling.py).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import RobustScaler, StandardScaler


def add_derived_features(df: pd.DataFrame) -> pd.DataFrame:
    """Variables derivadas reproducibles a partir de columnas disponibles.

    - hour: hora del día a partir de 'Time' (segundos desde la primera transacción).
    - log_amount: log(1+monto), reduce la asimetría del monto.
    Si el dataset incluye un identificador de cliente ('customer_id') se agregan variables
    de comportamiento (monto relativo al historial y frecuencia), como pide RF-02.
    """
    out = df.copy()
    if "Time" in out.columns:
        out["hour"] = (out["Time"].astype(float) // 3600) % 24
    if "Amount" in out.columns:
        out["log_amount"] = np.log1p(out["Amount"].astype(float).clip(lower=0))
    if "customer_id" in out.columns and "Amount" in out.columns:
        g = out.groupby("customer_id")["Amount"]
        mean = g.transform("mean")
        out["amount_rel_customer"] = out["Amount"] / mean.replace(0, np.nan)
        out["customer_tx_count"] = g.transform("count")
    return out


def derived_feature_names(df_columns: list[str]) -> list[str]:
    names = []
    if "Time" in df_columns:
        names.append("hour")
    if "Amount" in df_columns:
        names.append("log_amount")
    if "customer_id" in df_columns and "Amount" in df_columns:
        names += ["amount_rel_customer", "customer_tx_count"]
    return names


def build_preprocessor(features: list[str]) -> ColumnTransformer:
    """Imputación por mediana + escalado. Monto y tiempo usan RobustScaler (outliers)."""
    robust = [f for f in features if f in ("Amount", "Time", "amount_rel_customer", "customer_tx_count")]
    standard = [f for f in features if f not in robust]
    transformers = []
    if standard:
        transformers.append(("std", Pipeline([("imp", SimpleImputer(strategy="median")),
                                               ("sc", StandardScaler())]), standard))
    if robust:
        transformers.append(("rob", Pipeline([("imp", SimpleImputer(strategy="median")),
                                               ("sc", RobustScaler())]), robust))
    ct = ColumnTransformer(transformers, remainder="drop", verbose_feature_names_out=False)
    ct.set_output(transform="pandas")
    return ct


def clean(df: pd.DataFrame, target: str | None) -> tuple[pd.DataFrame, dict]:
    """Limpieza mínima registrada: elimina filas sin etiqueta e infinitos."""
    log = {"rows_in": int(len(df))}
    out = df.replace([np.inf, -np.inf], np.nan)
    if target and target in out.columns:
        out = out[out[target].notna()]
        out[target] = out[target].astype(int)
    log["rows_out"] = int(len(out))
    return out, log
