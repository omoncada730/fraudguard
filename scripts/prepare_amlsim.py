"""Prepara transactions.csv (simulador de lavado de dinero tipo AMLSim) para FraudGuard.

Problemas del archivo original que este script corrige:
  - ALERT_ID revela la etiqueta (≠ -1 exactamente en las transacciones fraudulentas): se elimina.
  - TX_ID, SENDER_ACCOUNT_ID y RECEIVER_ACCOUNT_ID son identificadores: no se usan como variables
    (TX_ID se conserva como external_id, que FraudGuard ignora como variable).
  - TIMESTAMP es un contador de pasos (0–199) que sólo crece: se usa para calcular ventanas y para la partición
    temporal, pero no como variable (se guarda como texto en PASO).
  - TX_TYPE es constante (TRANSFER): se descarta.
  - La etiqueta de accounts.csv no se usa: también revelaría la respuesta.

Variables (todas con información de pasos ANTERIORES al de la transacción, ventana cerrada a la izquierda):
  Amount                                   monto de la transferencia (FraudGuard deriva log_amount)
  SND_OUT_CNT_{1,7}  · SND_OUT_AMT_AVG_7   envíos del emisor y su monto promedio
  SND_IN_CNT_{1,7}   · SND_IN_AMT_AVG_7    recepciones del emisor (¿recibe y reenvía?)
  SND_OUT_PARTNERS                         nº de destinatarios distintos del emisor hasta el paso anterior
  RCV_IN_CNT_{1,7}   · RCV_IN_AMT_AVG_7    recepciones del receptor
  RCV_OUT_CNT_7                            envíos del receptor
  RCV_IN_PARTNERS                          nº de emisores distintos que le han enviado al receptor
  AMOUNT_REL_SND_OUT_7                     monto / monto promedio enviado por el emisor en 7 pasos
  AMOUNT_REL_SND_IN_7                      monto / monto promedio recibido por el emisor en 7 pasos

Partición temporal (se descartan los pasos 0–6 por calentamiento de la ventana de 7 pasos):
  aml_train.csv         pasos 7–139
  aml_lote_A.csv        pasos 140–169
  aml_lote_B.csv        pasos 170–199
Con --sin-monto se generan además las variantes *_sin_monto.csv sin Amount ni sus razones, para comprobar si el
modelo aprende patrones de comportamiento y no sólo el rango de montos del simulador.

Uso: python -I scripts/prepare_amlsim.py [--src transactions.csv] [--sin-monto]
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser()
ap.add_argument("--src", default=str(ROOT / "transactions.csv"))
ap.add_argument("--out", default=str(ROOT / "data" / "aml"))
ap.add_argument("--sin-monto", action="store_true")
A = ap.parse_args()
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

t0 = time.time()
OUT = Path(A.out)
OUT.mkdir(parents=True, exist_ok=True)
df = pd.read_csv(A.src).sort_values(["TIMESTAMP", "TX_ID"], kind="stable").reset_index(drop=True)
print(f"{len(df):,} transacciones, {int(df.IS_FRAUD.sum()):,} fraudulentas ({df.IS_FRAUD.mean()*100:.3f} %), "
      f"pasos {df.TIMESTAMP.min()}–{df.TIMESTAMP.max()}")

n_acc = int(max(df.SENDER_ACCOUNT_ID.max(), df.RECEIVER_ACCOUNT_ID.max())) + 1
n_step = int(df.TIMESTAMP.max()) + 1
snd, rcv, step = df.SENDER_ACCOUNT_ID.to_numpy(), df.RECEIVER_ACCOUNT_ID.to_numpy(), df.TIMESTAMP.to_numpy()
amt = df.TX_AMOUNT.to_numpy(dtype=float)


def grid(acc, values=None):
    """Matriz cuentas × pasos con conteos (o sumas) y su acumulado, con una columna 0 de relleno."""
    g = np.zeros((n_acc, n_step), dtype=float)
    np.add.at(g, (acc, step), 1.0 if values is None else values)
    return np.concatenate([np.zeros((n_acc, 1)), np.cumsum(g, axis=1)], axis=1)


def window(cum, acc, w):
    """Suma en los pasos [t-w, t-1] (excluye el paso actual) para cada transacción."""
    hi = step                      # acumulado hasta t-1 está en la columna t
    lo = np.maximum(step - w, 0)
    return cum[acc, hi] - cum[acc, lo]


out_cnt, out_amt = grid(snd), grid(snd, amt)
in_cnt, in_amt = grid(rcv), grid(rcv, amt)

feat = {}
feat["Amount"] = np.round(amt, 2)
for w in (1, 7):
    feat[f"SND_OUT_CNT_{w}"] = window(out_cnt, snd, w)
    feat[f"SND_IN_CNT_{w}"] = window(in_cnt, snd, w)
    feat[f"RCV_IN_CNT_{w}"] = window(in_cnt, rcv, w)
feat["RCV_OUT_CNT_7"] = window(out_cnt, rcv, 7)


def avg(num, den):
    return np.round(np.divide(num, den, out=np.zeros_like(num), where=den > 0), 4)


snd_out_avg = avg(window(out_amt, snd, 7), feat["SND_OUT_CNT_7"])
snd_in_avg = avg(window(in_amt, snd, 7), feat["SND_IN_CNT_7"])
feat["SND_OUT_AMT_AVG_7"] = snd_out_avg
feat["SND_IN_AMT_AVG_7"] = snd_in_avg
feat["RCV_IN_AMT_AVG_7"] = avg(window(in_amt, rcv, 7), feat["RCV_IN_CNT_7"])
feat["AMOUNT_REL_SND_OUT_7"] = avg(amt, snd_out_avg)
feat["AMOUNT_REL_SND_IN_7"] = avg(amt, snd_in_avg)

# Contrapartes distintas hasta el paso anterior (primera aparición de cada par emisor→receptor)
pairs = pd.DataFrame({"s": snd, "r": rcv, "t": step})
first = pairs.groupby(["s", "r"], sort=False).t.min().reset_index()
new_out = np.zeros((n_acc, n_step)); np.add.at(new_out, (first.s.to_numpy(), first.t.to_numpy()), 1)
new_in = np.zeros((n_acc, n_step)); np.add.at(new_in, (first.r.to_numpy(), first.t.to_numpy()), 1)
cum_out_p = np.concatenate([np.zeros((n_acc, 1)), np.cumsum(new_out, axis=1)], axis=1)
cum_in_p = np.concatenate([np.zeros((n_acc, 1)), np.cumsum(new_in, axis=1)], axis=1)
feat["SND_OUT_PARTNERS"] = cum_out_p[snd, step]
feat["RCV_IN_PARTNERS"] = cum_in_p[rcv, step]
print(f"Variables calculadas [{time.time()-t0:.0f}s]")

out = pd.DataFrame({"external_id": df.TX_ID.astype(int), "PASO": "paso " + df.TIMESTAMP.astype(str)})
for k, v in feat.items():
    out[k] = v
out["IS_FRAUD"] = df.IS_FRAUD.astype(int)

parts = {"aml_train": (step >= 7) & (step <= 139), "aml_lote_A": (step >= 140) & (step <= 169),
         "aml_lote_B": step >= 170}
amount_cols = ["Amount", "AMOUNT_REL_SND_OUT_7", "AMOUNT_REL_SND_IN_7"]
for name, mask in parts.items():
    part = out[mask]
    part.to_csv(OUT / f"{name}.csv", index=False)
    print(f"{name}.csv: {len(part):,} filas, {int(part.IS_FRAUD.sum()):,} fraudes ({part.IS_FRAUD.mean()*100:.3f} %)")
    if A.sin_monto:
        part.drop(columns=amount_cols).to_csv(OUT / f"{name}_sin_monto.csv", index=False)
print(f"Columna objetivo: IS_FRAUD · {len(feat)} variables · total {time.time()-t0:.0f}s")
