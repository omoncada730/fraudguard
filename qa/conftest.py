"""Batería de QA destructiva de FraudGuard (intenta romper el sistema).

Se ejecuta aparte de las pruebas oficiales:  python -m pytest qa -v
Usa una base de datos y carpetas temporales propias; no toca data/ ni artifacts/ del proyecto.
"""
import os
import secrets
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

_tmp = tempfile.mkdtemp(prefix="fraudguard_qa_")
os.environ["FG_DATA_DIR"] = _tmp
os.environ["FG_UPLOAD_DIR"] = str(Path(_tmp) / "uploads")
os.environ["FG_ARTIFACT_DIR"] = str(Path(_tmp) / "artifacts")
os.environ["FG_DATABASE_URL"] = f"sqlite:///{Path(_tmp, 'qa.db').as_posix()}"

import io  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from make_sample import make  # noqa: E402

API = "/api/v1"


def csv_bytes(df) -> io.BytesIO:
    return io.BytesIO(df.to_csv(index=False).encode())


@pytest.fixture(scope="session")
def app():
    from backend.app.main import app as _app
    return _app


@pytest.fixture(scope="session")
def sample_df():
    return make(6000, 0.012, seed=11)


@pytest.fixture(scope="session")
def admin(app):
    """Cliente autenticado como el administrador inicial (credenciales de la configuración de prueba)."""
    from backend.app.config import settings
    with TestClient(app) as c:
        r = c.post(f"{API}/auth/login", json={"email": settings.ADMIN_EMAIL, "password": settings.ADMIN_PASSWORD})
        assert r.status_code == 200, r.text
        c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        yield c


@pytest.fixture(scope="session")
def make_user(app, admin):
    """Crea un usuario de prueba con contraseña aleatoria y devuelve (cliente autenticado, datos)."""
    def _make(role: str, tag: str = ""):
        email = f"qa_{role}{tag}_{secrets.token_hex(3)}@qa.test"
        pw = secrets.token_urlsafe(12) + "aA1!"
        r = admin.post(f"{API}/users", json={"email": email, "password": pw, "role": role, "full_name": "QA"})
        assert r.status_code == 201, r.text
        c = TestClient(app)
        tok = c.post(f"{API}/auth/login", json={"email": email, "password": pw}).json()["access_token"]
        c.headers["Authorization"] = f"Bearer {tok}"
        return c, {"email": email, "password": pw, "id": r.json()["id"], "token": tok}
    return _make


@pytest.fixture(scope="session")
def roles(make_user):
    return {r: make_user(r)[0] for r in ("analista", "auditor", "jefe_riesgo")}


@pytest.fixture(scope="session")
def dataset(admin, sample_df):
    r = admin.post(f"{API}/datasets", files={"file": ("qa.csv", csv_bytes(sample_df), "text/csv")},
                   data={"name": "qa", "target_column": "Class"})
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture(scope="session")
def active_model(admin, dataset):
    """Entrena y promueve un modelo XGBoost pequeño para poder puntuar."""
    from backend.app.worker import process_one
    cfg = admin.post(f"{API}/model-configs", json={"name": "qa-xgb", "algorithm": "xgboost",
                                                   "params": {"n_estimators": 40}, "resampling": "smote"}).json()
    job = admin.post(f"{API}/training-jobs", json={"dataset_id": dataset["id"], "config_id": cfg["id"]}).json()
    assert process_one()
    job = admin.get(f"{API}/training-jobs/{job['id']}").json()
    assert job["status"] == "done", job["log"]
    r = admin.post(f"{API}/trained-models/{job['model_id']}/promote", json={"force": True, "reason": "batería de QA"})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="session")
def features(sample_df):
    """Una transacción válida (sin etiqueta)."""
    return sample_df.drop(columns="Class").iloc[0].to_dict()


@pytest.fixture(scope="session")
def fraud_rows(sample_df):
    return sample_df[sample_df["Class"] == 1].drop(columns="Class")
