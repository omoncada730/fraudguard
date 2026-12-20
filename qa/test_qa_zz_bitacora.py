"""QA · Integridad de la bitácora y de las puntuaciones (RF-07). Se ejecuta al final porque altera la base
de prueba: desactiva un trigger y modifica un registro para comprobar que la cadena de hash lo detecta."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DatabaseError

from conftest import API


def test_bitacora_valida_tras_toda_la_bateria(admin):
    v = admin.get(f"{API}/audit/verify").json()
    assert v["valid"], v
    assert v["entries_checked"] > 50


def test_bitacora_registra_intentos_fallidos_de_login(admin):
    r = admin.get(f"{API}/audit", params={"action": "login_failed"}).json()
    assert r["total"] >= 1


@pytest.mark.parametrize("sql", ["UPDATE audit_log SET actor = 'atacante'", "DELETE FROM audit_log WHERE id = 1",
                                 "UPDATE scores SET probability = 0"])
def test_triggers_impiden_alterar_registros(admin, sql):
    from backend.app.db import engine
    with engine.begin() as conn:
        with pytest.raises(DatabaseError):
            conn.execute(text(sql))


def test_puntuaciones_no_se_pueden_borrar(admin):
    """Riesgo: hay triggers contra UPDATE en scores, pero no contra DELETE. Borrar puntuaciones elimina la
    evidencia de qué decidió el modelo."""
    from backend.app.db import engine
    with engine.begin() as conn:
        n = conn.execute(text("SELECT COUNT(*) FROM scores")).scalar()
        assert n > 0
    with pytest.raises(DatabaseError):
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM scores WHERE id = (SELECT MAX(id) FROM scores "
                              "WHERE id NOT IN (SELECT score_id FROM alerts))"))


def test_manipulacion_directa_es_detectada_por_la_cadena(admin):
    """Un administrador de la base desactiva el trigger y cambia un registro: la verificación debe fallar
    y señalar el registro alterado."""
    from backend.app.db import engine
    with engine.begin() as conn:
        target = conn.execute(text("SELECT id FROM audit_log WHERE action = 'login' ORDER BY id LIMIT 1")).scalar()
        conn.execute(text("DROP TRIGGER audit_log_no_update"))
        conn.execute(text("UPDATE audit_log SET actor = 'otra-persona' WHERE id = :i"), {"i": target})
    v = admin.get(f"{API}/audit/verify").json()
    assert v["valid"] is False and v["broken_at"] == target
