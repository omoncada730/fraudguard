"""Prueba de latencia de la API de puntuación en línea (RNF-01: P95 ≤ 300 ms por transacción).

Uso (con la API corriendo y un modelo activo):
  python scripts/latency_test.py --n 300 --concurrency 4
"""
from __future__ import annotations

import argparse
import sys
import os
import statistics
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import numpy as np
import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--api", default=os.getenv("FG_API_URL", "http://127.0.0.1:8010"))
ap.add_argument("--email", default=os.getenv("FG_ADMIN_EMAIL", "admin@fraudguard.local"))
ap.add_argument("--password", default=os.getenv("FG_ADMIN_PASSWORD", "Admin123!"))
ap.add_argument("--csv", default="data/samples/batch_normal.csv")
ap.add_argument("--n", type=int, default=300)
ap.add_argument("--concurrency", type=int, default=4)
a = ap.parse_args()
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

base = a.api.rstrip("/") + "/api/v1"
tok = httpx.post(f"{base}/auth/login", json={"email": a.email, "password": a.password}).json()["access_token"]
H = {"Authorization": f"Bearer {tok}"}
rows = pd.read_csv(a.csv).drop(columns=["Class"], errors="ignore").sample(a.n, replace=True, random_state=1)
rows = rows.to_dict(orient="records")

client = httpx.Client(headers=H, timeout=30)


def one(row):
    t = time.perf_counter()
    r = client.post(f"{base}/score", json={"features": row})
    r.raise_for_status()
    return (time.perf_counter() - t) * 1000


client.post(f"{base}/score", json={"features": rows[0]})  # calentamiento (carga del modelo)
t0 = time.perf_counter()
with ThreadPoolExecutor(a.concurrency) as ex:
    lat = list(ex.map(one, rows))
total = time.perf_counter() - t0
p50, p95, p99 = np.percentile(lat, [50, 95, 99])
print(f"Solicitudes: {len(lat)} · concurrencia {a.concurrency} · throughput {len(lat)/total:.1f} tx/s")
print(f"Latencia extremo a extremo (ms): media {statistics.mean(lat):.1f} · P50 {p50:.1f} · P95 {p95:.1f} · P99 {p99:.1f}")
print("RNF-01 (P95 <= 300 ms):", "CUMPLE" if p95 <= 300 else "NO CUMPLE")
