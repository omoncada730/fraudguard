"""Configuración por variables de entorno (ver .env.example)."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv() -> None:
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


_load_dotenv()


class Settings:
    DATA_DIR = Path(os.getenv("FG_DATA_DIR", ROOT / "data"))
    DATABASE_URL = os.getenv("FG_DATABASE_URL", f"sqlite:///{(DATA_DIR / 'fraudguard.db').as_posix()}")
    UPLOAD_DIR = Path(os.getenv("FG_UPLOAD_DIR", DATA_DIR / "uploads"))
    ARTIFACT_DIR = Path(os.getenv("FG_ARTIFACT_DIR", ROOT / "artifacts"))
    SECRET_KEY = os.getenv("FG_SECRET_KEY", "")
    TOKEN_MINUTES = int(os.getenv("FG_TOKEN_MINUTES", "480"))
    ADMIN_EMAIL = os.getenv("FG_ADMIN_EMAIL", "admin@fraudguard.local")
    ADMIN_PASSWORD = os.getenv("FG_ADMIN_PASSWORD", "Admin123!")
    # Criterios de promoción (RNF-02 / RF-10)
    PROMOTE_MIN_RECALL = float(os.getenv("FG_PROMOTE_MIN_RECALL", "0.85"))
    PROMOTE_MIN_AUC_PR = float(os.getenv("FG_PROMOTE_MIN_AUC_PR", "0.80"))
    MAX_BATCH_EXPLANATIONS = int(os.getenv("FG_MAX_BATCH_EXPLANATIONS", "500"))
    WORKER_POLL_SECONDS = float(os.getenv("FG_WORKER_POLL_SECONDS", "2"))
    # Bloqueo temporal del ingreso tras intentos fallidos (RNF-04)
    LOGIN_MAX_ATTEMPTS = int(os.getenv("FG_LOGIN_MAX_ATTEMPTS", "5"))
    LOGIN_LOCK_MINUTES = float(os.getenv("FG_LOGIN_LOCK_MINUTES", "15"))


settings = Settings()
for d in (settings.DATA_DIR, settings.UPLOAD_DIR, settings.ARTIFACT_DIR):
    Path(d).mkdir(parents=True, exist_ok=True)

if not settings.SECRET_KEY:
    # Clave aleatoria persistida en data/.secret_key (compartida por API y worker)
    import secrets
    _kf = Path(settings.DATA_DIR) / ".secret_key"
    if not _kf.exists():
        _kf.write_text(secrets.token_urlsafe(48), encoding="utf-8")
    settings.SECRET_KEY = _kf.read_text(encoding="utf-8").strip()
