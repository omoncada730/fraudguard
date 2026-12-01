"""Carga el dataset real (creditcard.csv, Worldline & ML Group–ULB) a través de la API y
encola la batería de modelos del OE3. Requiere la API y el worker corriendo (python run_all.py).

Uso:  python scripts/train_real.py [--csv data/real/creditcard.csv] [--dataset-id N]
"""
from __future__ import annotations

import argparse
import os
import sys
import time

import httpx

ap = argparse.ArgumentParser()
ap.add_argument("--api", default=os.getenv("FG_API_URL", "http://127.0.0.1:8010"))
ap.add_argument("--email", default=os.getenv("FG_ADMIN_EMAIL", "admin@fraudguard.local"))
ap.add_argument("--password", default=os.getenv("FG_ADMIN_PASSWORD", "Admin123!"))
ap.add_argument("--csv", default="data/real/creditcard.csv")
ap.add_argument("--dataset-id", type=int, help="usar un dataset ya cargado")
ap.add_argument("--name", default="creditcard ULB (real)", help="nombre del dataset al cargarlo")
ap.add_argument("--prefix", default="real", help="prefijo de los nombres de modelo")
ap.add_argument("--target", default="Class", help="columna objetivo")
ap.add_argument("--credentials", default="data/credenciales_admin.txt",
                help="archivo con líneas 'Usuario:' y 'Contraseña:' (si existe, tiene prioridad)")
ap.add_argument("--skip-mlp", action="store_true", help="omite la red neuronal (lenta en datasets grandes)")
ap.add_argument("--quick", action="store_true",
                help="sólo los modelos relevantes: XGBoost (pesos, SMOTE, híbrido), Random Forest y regresión logística")
a = ap.parse_args()
if os.path.exists(a.credentials):
    for line in open(a.credentials, encoding="utf-8"):
        if line.startswith("Usuario:"):
            a.email = line.split(":", 1)[1].strip()
        elif line.startswith("Contraseña:"):
            a.password = line.split(":", 1)[1].strip()
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

BASE = a.api.rstrip("/") + "/api/v1"
tok = httpx.post(f"{BASE}/auth/login", json={"email": a.email, "password": a.password}).json()["access_token"]
c = httpx.Client(headers={"Authorization": f"Bearer {tok}"}, timeout=1800)

if a.dataset_id:
    ds = c.get(f"{BASE}/datasets/{a.dataset_id}").json()
else:
    with open(a.csv, "rb") as f:
        r = c.post(f"{BASE}/datasets", files={"file": (os.path.basename(a.csv), f, "text/csv")},
                   data={"name": a.name, "target_column": a.target})
    r.raise_for_status()
    ds = r.json()
print(f"Dataset #{ds['id']}: {ds['rows']:,} filas, {ds['n_fraud']} fraudes ({ds['fraud_rate']*100:.3f} %)")

P = a.prefix
XGB = {"n_estimators": 400, "max_depth": 6, "learning_rate": 0.05}
# (nombre, algoritmo, hiperparámetros, remuestreo, criterio de umbral)
BATTERY = [
    (f"{P}-logreg-balanced", "logistic_regression", {"class_weight": "balanced"}, "none", "f1"),
    (f"{P}-logreg-smote", "logistic_regression", {"class_weight": "none"}, "smote", "f1"),
    (f"{P}-rf", "random_forest", {"n_estimators": 300, "max_depth": 16, "min_samples_leaf": 5}, "none", "f1"),
    (f"{P}-xgb", "xgboost", XGB, "none", "f1"),
    (f"{P}-xgb-recall85", "xgboost", XGB, "none", "recall"),
    (f"{P}-xgb-smote", "xgboost", XGB | {"scale_pos_weight": 1}, "smote", "f1"),
    (f"{P}-xgb-hibrido", "xgboost", XGB | {"scale_pos_weight": 1}, "smote_under", "f1"),
    (f"{P}-iforest", "isolation_forest", {"n_estimators": 300, "max_samples": 1024}, "none", "f1"),
    (f"{P}-mlp-smote", "mlp", {"hidden_layers": "64,32", "max_iter": 50}, "smote", "f1"),
]
if a.skip_mlp:
    BATTERY = [b for b in BATTERY if b[1] != "mlp"]
if a.quick:
    keep = ("-xgb", "-xgb-smote", "-xgb-hibrido", "-rf", "-logreg-balanced")
    BATTERY = [b for b in BATTERY if b[0].endswith(keep)]
jobs = []
for name, alg, params, rs, thr in BATTERY:
    cfg = c.post(f"{BASE}/model-configs", json={"name": name, "algorithm": alg, "params": params, "resampling": rs,
                                                "seed": 42, "threshold_strategy": thr, "target_recall": 0.85}).json()
    j = c.post(f"{BASE}/training-jobs", json={"dataset_id": ds["id"], "config_id": cfg["id"]}).json()
    jobs.append(j["id"])
    print(f"  encolado #{j['id']} {name}")

t0 = time.time()
while True:
    st = [c.get(f"{BASE}/training-jobs/{j}").json() for j in jobs]
    pending = [s for s in st if s["status"] in ("queued", "running")]
    if not pending:
        break
    run = next((s for s in st if s["status"] == "running"), None)
    print(f"  [{time.time()-t0:5.0f}s] pendientes {len(pending)}" + (f" · {run['config_name']} {run['progress']}%" if run else ""))
    time.sleep(15)

print(f"\n{'Modelo':24} {'Prec':>6} {'Recall':>6} {'F1':>6} {'AUC-PR':>7} {'MCC':>6} {'FP':>5} {'FN':>4} {'Ajuste':>8}")
for s in st:
    if s["status"] != "done":
        print(f"{s['config_name']:24} FALLÓ: {s['error']}")
        continue
    m = c.get(f"{BASE}/trained-models/{s['model_id']}").json()
    t = m["metrics"]["test"]
    print(f"{m['version']:24} {t['precision']:6.3f} {t['recall']:6.3f} {t['f1']:6.3f} {t['auc_pr']:7.3f} {t['mcc']:6.3f} "
          f"{t['confusion']['fp']:5d} {t['confusion']['fn']:4d} {m['report']['timing']['fit_seconds']:7.1f}s")
