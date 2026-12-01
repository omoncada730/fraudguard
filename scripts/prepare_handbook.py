"""Prepara el dataset simulado del Fraud Detection Handbook (Le Borgne, Siblini, Lebichot y Bontempi, 2022;
ULB y Worldline) para FraudGuard.

Entrada: data/handbook/raw_repo/data/*.pkl (183 días, 2018-04-01 a 2018-09-30), previamente verificados con
         scripts/scan_pickles.py.
Salida:  data/handbook/handbook_train.csv      abril–julio  (para entrenar)
         data/handbook/handbook_lote_2018-08.csv agosto     (lote posterior, con etiqueta)
         data/handbook/handbook_lote_2018-09.csv septiembre (lote posterior, con etiqueta)

Variables (transformación base del Handbook, cap. 3.3), todas calculadas sólo con información PASADA:
  Amount, Time                         monto y segundos DENTRO DEL DÍA (FraudGuard deriva hour y log_amount).
                                       No se usa el contador absoluto: crece sin límite y el modelo aprendería
                                       la fecha, lo que no generaliza a meses futuros.
  TX_DURING_WEEKEND, TX_DURING_NIGHT   indicadores de calendario
  CUSTOMER_NB_TX_{1,7,30}DAY           nº de transacciones del cliente en la ventana (incluye la actual)
  CUSTOMER_AVG_AMOUNT_{1,7,30}DAY      monto promedio del cliente en la ventana
  TERMINAL_NB_TX_{1,7,30}DAY           nº de transacciones del terminal en la ventana, con 7 días de retraso
  TERMINAL_RISK_{1,7,30}DAY            proporción de fraudes del terminal en esa ventana retrasada
                                       (el retraso simula que la etiqueta se conoce días después)
Se descartan los primeros 37 días (ventana de 30 días + 7 de retraso) del entrenamiento: en ese período
las variables de ventana están incompletas y no son comparables con los meses siguientes.
Se excluyen CUSTOMER_ID y TERMINAL_ID (identificadores) y TX_FRAUD_SCENARIO (revelaría la etiqueta).

Uso: python -I scripts/prepare_handbook.py [--delay 7]
     Con --delay distinto de 7 los archivos llevan el sufijo _d{delay} (p. ej. handbook_d1_train.csv). El período de
     entrenamiento es siempre desde 2018-05-08, para que las variantes sean comparables.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "handbook" / "raw_repo" / "data"
OUT = ROOT / "data" / "handbook"
WINDOWS = (1, 7, 30)
ap = argparse.ArgumentParser()
ap.add_argument("--delay", type=int, default=7, help="días de retraso de la etiqueta para el riesgo del terminal (1–7)")
ARGS = ap.parse_args()
DELAY = ARGS.delay
if not 1 <= DELAY <= 7:
    raise SystemExit("--delay debe estar entre 1 y 7")
SUFFIX = "" if DELAY == 7 else f"_d{DELAY}"
# Calentamiento fijo de 37 días (ventana máxima de 30 + retraso máximo de 7): mismo período para toda variante.
WARMUP_END = pd.Timestamp("2018-04-01") + pd.Timedelta(days=max(WINDOWS) + 7)   # 2018-05-08

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

t0 = time.time()
files = sorted(SRC.glob("*.pkl"))
df = pd.concat([pd.read_pickle(f) for f in files], ignore_index=True)
df["TX_DATETIME"] = pd.to_datetime(df["TX_DATETIME"])
print(f"Cargados {len(files)} días: {len(df):,} transacciones, {int(df.TX_FRAUD.sum()):,} fraudes "
      f"({df.TX_FRAUD.mean()*100:.3f} %), {df.CUSTOMER_ID.nunique():,} clientes, {df.TERMINAL_ID.nunique():,} terminales "
      f"[{time.time()-t0:.0f}s]")

df["TX_DURING_WEEKEND"] = (df.TX_DATETIME.dt.weekday >= 5).astype(int)
df["TX_DURING_NIGHT"] = (df.TX_DATETIME.dt.hour <= 6).astype(int)

# --- Comportamiento del cliente (ventanas que terminan en la transacción actual) ---
df = df.sort_values(["CUSTOMER_ID", "TX_DATETIME"], kind="stable").reset_index(drop=True)
g = df.set_index("TX_DATETIME").groupby("CUSTOMER_ID", sort=False)["TX_AMOUNT"]
for w in WINDOWS:
    s = g.rolling(f"{w}D").sum().to_numpy()
    c = g.rolling(f"{w}D").count().to_numpy()
    df[f"CUSTOMER_NB_TX_{w}DAY"] = c
    df[f"CUSTOMER_AVG_AMOUNT_{w}DAY"] = np.round(s / c, 4)
print(f"Variables de cliente listas [{time.time()-t0:.0f}s]")

# --- Riesgo del terminal con retraso de DELAY días ---
df = df.sort_values(["TERMINAL_ID", "TX_DATETIME"], kind="stable").reset_index(drop=True)
gt = df.set_index("TX_DATETIME").groupby("TERMINAL_ID", sort=False)["TX_FRAUD"]
nb_delay = gt.rolling(f"{DELAY}D").count().to_numpy()
fr_delay = gt.rolling(f"{DELAY}D").sum().to_numpy()
for w in WINDOWS:
    nb = gt.rolling(f"{DELAY + w}D").count().to_numpy() - nb_delay
    fr = gt.rolling(f"{DELAY + w}D").sum().to_numpy() - fr_delay
    df[f"TERMINAL_NB_TX_{w}DAY"] = nb
    df[f"TERMINAL_RISK_{w}DAY"] = np.round(np.divide(fr, nb, out=np.zeros_like(fr, dtype=float), where=nb > 0), 6)
print(f"Variables de terminal listas [{time.time()-t0:.0f}s]")

df = df.sort_values("TX_DATETIME", kind="stable").reset_index(drop=True)
out = pd.DataFrame({
    "external_id": df.TRANSACTION_ID.astype(int),
    "TX_DATETIME": df.TX_DATETIME.dt.strftime("%Y-%m-%d %H:%M:%S"),
    "Time": (df.TX_TIME_SECONDS.astype(int) % 86400),
    "Amount": df.TX_AMOUNT.round(2),
    "TX_DURING_WEEKEND": df.TX_DURING_WEEKEND,
    "TX_DURING_NIGHT": df.TX_DURING_NIGHT,
    **{c: df[c] for c in df.columns if c.startswith(("CUSTOMER_NB", "CUSTOMER_AVG", "TERMINAL_NB", "TERMINAL_RISK"))},
    "Class": df.TX_FRAUD.astype(int),
})

month = df.TX_DATETIME.dt.to_period("M").astype(str)
train = out[(month <= "2018-07") & (df.TX_DATETIME >= WARMUP_END)]
print(f"Retraso de etiqueta del terminal: {DELAY} días · entrenamiento desde {WARMUP_END:%Y-%m-%d}")
parts = {f"handbook{SUFFIX}_train.csv": train,
         f"handbook{SUFFIX}_lote_2018-08.csv": out[month == "2018-08"],
         f"handbook{SUFFIX}_lote_2018-09.csv": out[month == "2018-09"]}
for name, part in parts.items():
    part.to_csv(OUT / name, index=False)
    print(f"{name}: {len(part):,} filas, {int(part.Class.sum()):,} fraudes ({part.Class.mean()*100:.3f} %)")
scen = df.groupby("TX_FRAUD_SCENARIO").size().to_dict()
print(f"Escenarios de fraude (0 = legítima): {scen}")
print(f"Total {time.time()-t0:.0f}s")
