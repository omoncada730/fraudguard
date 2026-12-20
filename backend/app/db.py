"""Conexión SQLite (modo WAL) y creación del esquema, incluidos los triggers que hacen
inmutable la bitácora de auditoría (RF-07)."""
from __future__ import annotations

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings

is_sqlite = settings.DATABASE_URL.startswith("sqlite")
engine = create_engine(settings.DATABASE_URL,
                       connect_args={"check_same_thread": False, "timeout": 30} if is_sqlite else {},
                       pool_pre_ping=True)

if is_sqlite:
    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")      # lectores concurrentes (API, front, worker)
        cur.execute("PRAGMA busy_timeout=30000")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


AUDIT_TRIGGERS = [
    """CREATE TRIGGER IF NOT EXISTS audit_log_no_update BEFORE UPDATE ON audit_log
       BEGIN SELECT RAISE(ABORT, 'audit_log es inmutable (RF-07)'); END;""",
    """CREATE TRIGGER IF NOT EXISTS audit_log_no_delete BEFORE DELETE ON audit_log
       BEGIN SELECT RAISE(ABORT, 'audit_log es inmutable (RF-07)'); END;""",
    """CREATE TRIGGER IF NOT EXISTS scores_no_update BEFORE UPDATE ON scores
       BEGIN SELECT RAISE(ABORT, 'las puntuaciones registradas son inmutables (RF-07)'); END;""",
    """CREATE TRIGGER IF NOT EXISTS scores_no_delete BEFORE DELETE ON scores
       BEGIN SELECT RAISE(ABORT, 'las puntuaciones registradas son inmutables (RF-07)'); END;""",
]

# Columnas agregadas después de la primera versión del esquema: (tabla, columna, DDL)
ADDED_COLUMNS = [("users", "totp_pending", "VARCHAR(64)")]


def init_db() -> None:
    from . import models_db  # noqa: F401  (registra tablas)
    from .security import hash_password

    Base.metadata.create_all(engine)
    if is_sqlite:
        with engine.begin() as conn:
            for table, col, ddl in ADDED_COLUMNS:
                if col not in {r[1] for r in conn.execute(text(f"PRAGMA table_info({table})"))}:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}"))
            for ddl in AUDIT_TRIGGERS:
                conn.execute(text(ddl))
    with SessionLocal() as s:
        if not s.query(models_db.User).first():
            s.add(models_db.User(email=settings.ADMIN_EMAIL, full_name="Administrador",
                                 password_hash=hash_password(settings.ADMIN_PASSWORD), role="admin"))
            s.commit()


def get_session():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()
