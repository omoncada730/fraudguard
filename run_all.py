"""Levanta los tres componentes en procesos separados (RNF-07: desplegables de forma independiente):
  - API FastAPI     http://127.0.0.1:8010   (docs: /docs)
  - Worker de entrenamiento
  - Front Flask     http://127.0.0.1:5000
Uso:  python run_all.py      (Ctrl+C para detener)
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = sys.executable
API_PORT = os.getenv("FG_API_PORT", "8010")
FRONT_PORT = os.getenv("FG_FRONT_PORT", "5000")

procs = {
    "api": [PY, "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", API_PORT],
    "worker": [PY, "-m", "backend.app.worker"],
    "front": [PY, "-m", "frontend.app"],
}


def main():
    env = os.environ | {"FG_API_URL": f"http://127.0.0.1:{API_PORT}", "FG_FRONT_PORT": FRONT_PORT,
                        "PYTHONUNBUFFERED": "1"}
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    running = {}
    running["api"] = subprocess.Popen(procs["api"], cwd=ROOT, env=env)
    time.sleep(3)  # la API crea el esquema de BD antes de que arranquen los demás
    for name in ("worker", "front"):
        running[name] = subprocess.Popen(procs[name], cwd=ROOT, env=env)
    print(f"\n  FraudGuard listo ->  front http://127.0.0.1:{FRONT_PORT}   ·   API http://127.0.0.1:{API_PORT}/docs\n")
    try:
        while True:
            for name, p in running.items():
                if p.poll() is not None:
                    print(f"[run_all] el proceso '{name}' terminó con código {p.returncode}; deteniendo todo.")
                    raise KeyboardInterrupt
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for p in running.values():
            p.terminate()
        for p in running.values():
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()


if __name__ == "__main__":
    main()
