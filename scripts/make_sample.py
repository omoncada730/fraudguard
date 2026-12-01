"""Genera un dataset SINTÉTICO con el mismo esquema que el de Worldline & ML Group–ULB
(Time, V1..V28, Amount, Class) para probar la aplicación sin descargar el original.

Uso:
  python scripts/make_sample.py --rows 30000 --fraud-rate 0.005 --out data/samples/sample_creditcard.csv
  python scripts/make_sample.py --rows 3000 --drift 1.5 --out data/samples/batch_drift.csv   # lote con deriva
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd


def make(rows: int, fraud_rate: float, seed: int, drift: float = 0.0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    n_fraud = max(int(rows * fraud_rate), 12)
    n_legit = rows - n_fraud
    V_legit = rng.normal(0, 1, size=(n_legit, 28))
    shift = np.zeros(28)
    shift[[0, 2, 3, 9, 11, 13, 16]] = [-2.5, -3.0, 2.8, -2.2, -2.6, -3.2, -2.9]  # patrón de fraude
    V_fraud = rng.normal(shift, 1.6, size=(n_fraud, 28))
    V = np.vstack([V_legit, V_fraud])
    y = np.r_[np.zeros(n_legit, int), np.ones(n_fraud, int)]
    amount = np.r_[rng.lognormal(3.2, 1.3, n_legit), rng.lognormal(4.2, 1.6, n_fraud)].round(2)
    time = np.r_[rng.uniform(0, 172800, n_legit), rng.uniform(0, 172800, n_fraud)].round(0)
    if drift:
        V[:, [1, 4, 6]] += drift
        amount = (amount * (1 + drift)).round(2)
    df = pd.DataFrame(V.round(6), columns=[f"V{i}" for i in range(1, 29)])
    df.insert(0, "Time", time)
    df["Amount"] = amount
    df["Class"] = y
    return df.sample(frac=1, random_state=seed).sort_values("Time").reset_index(drop=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=int, default=30000)
    ap.add_argument("--fraud-rate", type=float, default=0.005)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--drift", type=float, default=0.0)
    ap.add_argument("--no-label", action="store_true", help="omite la columna Class (lote para puntuar)")
    ap.add_argument("--out", default="data/samples/sample_creditcard.csv")
    a = ap.parse_args()
    df = make(a.rows, a.fraud_rate, a.seed, a.drift)
    if a.no_label:
        df = df.drop(columns="Class")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(a.out, index=False)
    print(f"{a.out}: {len(df)} filas" + ("" if a.no_label else f", {int(df['Class'].sum())} fraudes"))
