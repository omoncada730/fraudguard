"""Tratamiento del desbalance (§2.3). Se aplica EXCLUSIVAMENTE al subconjunto de
entrenamiento, para evitar fuga de datos; validación y prueba conservan la
prevalencia real del fraude."""
from __future__ import annotations

import pandas as pd

STRATEGIES = {
    "none": "Sin remuestreo (opcionalmente usar pesos de clase del modelo)",
    "smote": "SMOTE (Chawla et al., 2002) – sobremuestreo sintético de la minoría",
    "undersample": "Submuestreo aleatorio de la clase mayoritaria",
    "smote_under": "Híbrido: SMOTE a 10 % + submuestreo a 50 % (Mienye y Sun, 2023)",
    "smote_tomek": "SMOTE + limpieza de enlaces de Tomek",
}


def resample(X: pd.DataFrame, y: pd.Series, strategy: str, seed: int = 42) -> tuple[pd.DataFrame, pd.Series]:
    if strategy == "none":
        return X, y
    from imblearn.combine import SMOTETomek
    from imblearn.over_sampling import SMOTE
    from imblearn.pipeline import Pipeline
    from imblearn.under_sampling import RandomUnderSampler

    n_min = int((y == 1).sum())
    k = max(1, min(5, n_min - 1))
    if strategy == "smote":
        sampler = SMOTE(random_state=seed, k_neighbors=k)
    elif strategy == "undersample":
        sampler = RandomUnderSampler(random_state=seed)
    elif strategy == "smote_under":
        ratio = n_min / max(int((y == 0).sum()), 1)
        over = min(1.0, max(0.1, ratio * 1.05))
        sampler = Pipeline([("over", SMOTE(sampling_strategy=over, random_state=seed, k_neighbors=k)),
                            ("under", RandomUnderSampler(sampling_strategy=max(0.5, over), random_state=seed))])
    elif strategy == "smote_tomek":
        sampler = SMOTETomek(random_state=seed, smote=SMOTE(random_state=seed, k_neighbors=k))
    else:
        raise ValueError(f"Estrategia de remuestreo desconocida: {strategy}")
    Xr, yr = sampler.fit_resample(X, y)
    return Xr, yr
