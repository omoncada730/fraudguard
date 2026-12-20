"""QA · Seguridad: autenticación, tokens, matriz de permisos, segundo factor y archivos (RF-08, RNF-04)."""
from datetime import datetime, timedelta, timezone

import jwt
import pyotp
import pytest
from fastapi.testclient import TestClient

from conftest import API, csv_bytes

PROTEGIDOS = ["/datasets", "/model-configs", "/training-jobs", "/trained-models", "/alerts", "/batches",
              "/metrics/overview", "/drift-reports", "/audit", "/audit/verify", "/users", "/auth/me"]


def _with_token(app, token):
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {token}"
    return c


@pytest.mark.parametrize("path", PROTEGIDOS)
def test_endpoint_protegido_sin_token(app, admin, path):
    assert TestClient(app).get(API + path).status_code == 401


def test_token_firmado_con_otra_clave(app, admin):
    tok = jwt.encode({"sub": "1", "role": "admin", "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
                     "clave-del-atacante", algorithm="HS256")
    assert _with_token(app, tok).get(f"{API}/auth/me").status_code == 401


def test_token_alg_none(app, admin):
    tok = jwt.encode({"sub": "1", "role": "admin"}, key=None, algorithm="none")
    assert _with_token(app, tok).get(f"{API}/auth/me").status_code == 401


def test_token_expirado(app, admin):
    from backend.app.config import settings
    tok = jwt.encode({"sub": "1", "role": "admin", "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
                     settings.SECRET_KEY, algorithm="HS256")
    assert _with_token(app, tok).get(f"{API}/auth/me").status_code == 401


def test_token_basura(app, admin):
    assert _with_token(app, "no.es.un.jwt").get(f"{API}/auth/me").status_code == 401


@pytest.mark.parametrize("claims", [{}, {"sub": "abc"}, {"sub": None}], ids=["sin-sub", "sub-texto", "sub-nulo"])
def test_token_con_claims_malformados_no_produce_error_500(app, admin, claims):
    """Un token bien firmado pero con 'sub' ausente o no numérico debe rechazarse con 401, no caer en 500."""
    from backend.app.config import settings
    tok = jwt.encode(claims | {"exp": datetime.now(timezone.utc) + timedelta(hours=1)}, settings.SECRET_KEY,
                     algorithm="HS256")
    c = TestClient(app, raise_server_exceptions=False)
    c.headers["Authorization"] = f"Bearer {tok}"
    assert c.get(f"{API}/auth/me").status_code == 401


def test_token_de_usuario_inexistente(app, admin):
    from backend.app.config import settings
    tok = jwt.encode({"sub": "999999", "exp": datetime.now(timezone.utc) + timedelta(hours=1)}, settings.SECRET_KEY,
                     algorithm="HS256")
    assert _with_token(app, tok).get(f"{API}/auth/me").status_code == 401


def test_usuario_desactivado_pierde_acceso_con_token_vigente(app, admin, make_user):
    c, u = make_user("analista", "baja")
    assert c.get(f"{API}/auth/me").status_code == 200
    assert admin.post(f"{API}/users/{u['id']}/toggle").json()["active"] is False
    assert c.get(f"{API}/auth/me").status_code == 401
    r = TestClient(app).post(f"{API}/auth/login", json={"email": u["email"], "password": u["password"]})
    assert r.status_code == 401


# --------------------------------------------------------------------------- matriz de permisos
DENEGADOS = [
    ("analista", "post", "/users", {"email": "x@qa.test", "password": "12345678", "role": "admin"}),
    ("analista", "get", "/users", None),
    ("analista", "post", "/model-configs", {"name": "x", "algorithm": "xgboost"}),
    ("analista", "post", "/training-jobs", {"dataset_id": 1, "config_id": 1}),
    ("analista", "post", "/trained-models/1/promote", {"force": True, "reason": "escalada de privilegios"}),
    ("analista", "get", "/audit", None),
    ("analista", "get", "/audit/verify", None),
    ("auditor", "post", "/score", {"features": {"Amount": 1}}),
    ("auditor", "post", "/alerts/1/resolve", {"status": "falso_positivo"}),
    ("auditor", "post", "/model-configs", {"name": "x", "algorithm": "xgboost"}),
    ("auditor", "post", "/users/1/toggle", None),
    ("jefe_riesgo", "post", "/users", {"email": "y@qa.test", "password": "12345678", "role": "admin"}),
    ("jefe_riesgo", "post", "/users/1/toggle", None),
]


@pytest.mark.parametrize("rol,metodo,ruta,body", DENEGADOS, ids=[f"{r}-{m}-{p}" for r, m, p, _ in DENEGADOS])
def test_matriz_de_permisos(roles, rol, metodo, ruta, body):
    c = roles[rol]
    r = getattr(c, metodo)(API + ruta, json=body) if body is not None else getattr(c, metodo)(API + ruta)
    assert r.status_code == 403, f"{rol} pudo ejecutar {metodo.upper()} {ruta}: {r.status_code}"


def test_admin_no_puede_desactivarse_a_si_mismo(admin):
    me = admin.get(f"{API}/auth/me").json()
    assert admin.post(f"{API}/users/{me['id']}/toggle").status_code == 400


def test_validaciones_al_crear_usuario(admin, make_user):
    _, u = make_user("analista", "dup")
    assert admin.post(f"{API}/users", json={"email": "z@qa.test", "password": "12345678", "role": "root"}).status_code == 422
    assert admin.post(f"{API}/users", json={"email": "z2@qa.test", "password": "corta", "role": "analista"}).status_code == 422
    dup = {"email": "  " + u["email"].upper() + " ", "password": "12345678x", "role": "analista"}
    assert admin.post(f"{API}/users", json=dup).status_code == 409, "el correo duplicado con mayúsculas/espacios se aceptó"


@pytest.mark.parametrize("email", ["' OR '1'='1", "admin@fraudguard.local' --", "\" OR 1=1 --", "a" * 5000])
def test_inyeccion_en_login(app, admin, email):
    r = TestClient(app).post(f"{API}/auth/login", json={"email": email, "password": "' OR '1'='1"})
    assert r.status_code == 401


def test_login_bloquea_tras_intentos_fallidos(app, make_user):
    """Riesgo: sin límite de intentos se puede adivinar contraseñas por fuerza bruta.
    Se espera que tras 10 intentos fallidos la cuenta o la IP queden bloqueadas temporalmente (429 o 423)."""
    _, u = make_user("analista", "bruta")
    c = TestClient(app)
    codes = [c.post(f"{API}/auth/login", json={"email": u["email"], "password": f"mala{i}"}).status_code
             for i in range(12)]
    assert any(code in (423, 429) for code in codes), "12 intentos fallidos seguidos sin bloqueo ni demora"


def test_segundo_factor_obligatorio_una_vez_activado(app, make_user):
    c, u = make_user("analista", "2fa")
    secret = c.post(f"{API}/auth/totp/setup").json()["secret"]
    assert c.post(f"{API}/auth/totp/enable", params={"code": "000000"}).status_code == 400
    assert c.post(f"{API}/auth/totp/enable", params={"code": pyotp.TOTP(secret).now()}).status_code == 200
    anon = TestClient(app)
    login = {"email": u["email"], "password": u["password"]}
    assert anon.post(f"{API}/auth/login", json=login).status_code == 401
    assert anon.post(f"{API}/auth/login", json=login | {"totp": "123456"}).status_code == 401
    assert anon.post(f"{API}/auth/login", json=login | {"totp": pyotp.TOTP(secret).now()}).status_code == 200


def test_reconfigurar_2fa_no_desactiva_el_segundo_factor(app, make_user):
    """Riesgo: con un token robado, un atacante llama a /totp/setup y obtiene un secreto nuevo. El segundo
    factor debería seguir exigiendo el secreto anterior hasta confirmar el nuevo."""
    c, u = make_user("analista", "2fa-reset")
    old = c.post(f"{API}/auth/totp/setup").json()["secret"]
    assert c.post(f"{API}/auth/totp/enable", params={"code": pyotp.TOTP(old).now()}).status_code == 200
    c.post(f"{API}/auth/totp/setup")  # el atacante solicita un secreto nuevo con el token vigente
    r = TestClient(app).post(f"{API}/auth/login", json={"email": u["email"], "password": u["password"],
                                                        "totp": pyotp.TOTP(old).now()})
    assert r.status_code == 200, "el secreto TOTP del usuario fue reemplazado sin confirmación"


def test_bloqueo_tambien_rechaza_la_contrasena_correcta(app, make_user):
    """Durante el bloqueo ni siquiera la contraseña correcta entra, y se informa cuándo reintentar."""
    _, u = make_user("analista", "bloqueo")
    c = TestClient(app)
    for i in range(6):
        c.post(f"{API}/auth/login", json={"email": u["email"], "password": f"mala{i}"})
    r = c.post(f"{API}/auth/login", json={"email": u["email"], "password": u["password"]})
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0


def test_reconfiguracion_legitima_del_2fa(app, make_user):
    """El dueño reconfigura con un código vigente: el secreto anterior sigue valiendo hasta confirmar el nuevo."""
    c, u = make_user("analista", "2fa-ok")
    old = c.post(f"{API}/auth/totp/setup").json()["secret"]
    c.post(f"{API}/auth/totp/enable", params={"code": pyotp.TOTP(old).now()})
    new = c.post(f"{API}/auth/totp/setup", params={"code": pyotp.TOTP(old).now()}).json()["secret"]
    login = {"email": u["email"], "password": u["password"]}
    assert TestClient(app).post(f"{API}/auth/login", json=login | {"totp": pyotp.TOTP(old).now()}).status_code == 200
    assert c.post(f"{API}/auth/totp/enable", params={"code": pyotp.TOTP(new).now()}).status_code == 200
    assert TestClient(app).post(f"{API}/auth/login", json=login | {"totp": pyotp.TOTP(new).now()}).status_code == 200


@pytest.mark.parametrize("token", ["..%2F..%2Fetc%2Fpasswd", "../../x", "A" * 32, "0" * 31 + "g"])
def test_token_de_analisis_no_permite_recorrer_rutas(admin, token):
    r = admin.get(f"{API}/datasets/analysis/{token}")
    assert r.status_code in (400, 404)


def test_nombre_de_archivo_malicioso_no_escribe_fuera_de_uploads(admin, sample_df, tmp_path):
    from backend.app.config import settings
    nombre = "../../../qa_evil.csv"
    r = admin.post(f"{API}/datasets", files={"file": (nombre, csv_bytes(sample_df.head(2000)), "text/csv")},
                   data={"target_column": "Class"})
    assert r.status_code in (201, 422)
    assert not (settings.UPLOAD_DIR.parent.parent / "qa_evil.csv").exists()
    assert not (settings.UPLOAD_DIR.parent / "qa_evil.csv").exists()


def test_forzar_promocion_requiere_admin_y_justificacion(admin, roles, active_model, monkeypatch):
    from backend.app.config import settings
    monkeypatch.setattr(settings, "PROMOTE_MIN_RECALL", 1.01)  # ningún modelo cumple
    mid = active_model["id"]
    assert admin.post(f"{API}/trained-models/{mid}/promote", json={"force": False}).status_code == 409
    assert roles["jefe_riesgo"].post(f"{API}/trained-models/{mid}/promote",
                                     json={"force": True, "reason": "justificación suficiente"}).status_code == 403
    assert admin.post(f"{API}/trained-models/{mid}/promote", json={"force": True, "reason": "corta"}).status_code == 403
    assert admin.post(f"{API}/trained-models/{mid}/promote", json={"force": True, "reason": " " * 20}).status_code == 403
