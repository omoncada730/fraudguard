import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# BD y artefactos temporales: se fijan ANTES de importar la app
_tmp = tempfile.mkdtemp(prefix="fraudguard_test_")
os.environ["FG_DATA_DIR"] = _tmp
os.environ["FG_ARTIFACT_DIR"] = str(Path(_tmp) / "artifacts")
os.environ["FG_DATABASE_URL"] = f"sqlite:///{Path(_tmp, 'test.db').as_posix()}"

import pytest  # noqa: E402

sys.path.insert(0, str(ROOT / "scripts"))
from make_sample import make  # noqa: E402


@pytest.fixture(scope="session")
def sample_df():
    return make(8000, 0.01, seed=3)


@pytest.fixture(scope="session")
def client():
    """Cliente de la API autenticado como administrador (compartido por las pruebas de API)."""
    from fastapi.testclient import TestClient

    from backend.app.config import settings
    from backend.app.main import app
    with TestClient(app) as c:
        r = c.post("/api/v1/auth/login", json={"email": settings.ADMIN_EMAIL, "password": settings.ADMIN_PASSWORD})
        assert r.status_code == 200, r.text
        c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        yield c
