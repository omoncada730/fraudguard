"""M6 · Trazabilidad: registro encadenado por hash (cada entrada incluye el hash de la anterior)."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

from .models_db import AuditLog

GENESIS = "0" * 64


def _digest(prev: str, ts: str, actor: str, action: str, entity: str, entity_id, payload: dict) -> str:
    body = json.dumps([prev, ts, actor, action, entity, entity_id, payload], sort_keys=True,
                      ensure_ascii=False, default=str)
    return hashlib.sha256(body.encode()).hexdigest()


def write_audit(s: Session, actor: str, action: str, entity: str, entity_id=None, payload: dict | None = None) -> AuditLog:
    """Agrega una entrada. Debe llamarse dentro de la transacción que realiza la acción."""
    payload = json.loads(json.dumps(payload or {}, default=str))
    # En SQLite se toma el bloqueo de escritura antes de leer el último hash para evitar bifurcaciones.
    if s.bind.dialect.name == "sqlite":
        s.execute(text("UPDATE users SET id = id WHERE 0"))  # inicia transacción de escritura
    last = s.query(AuditLog).order_by(AuditLog.id.desc()).first()
    prev = last.hash if last else GENESIS
    ts = datetime.now(timezone.utc)
    eid = None if entity_id is None else str(entity_id)
    entry = AuditLog(ts=ts, actor=actor, action=action, entity=entity, entity_id=eid, payload=payload,
                     prev_hash=prev, hash=_digest(prev, ts.isoformat(), actor, action, entity, eid, payload))
    s.add(entry)
    s.flush()
    return entry


def verify_chain(s: Session) -> dict:
    prev = GENESIS
    n = 0
    for e in s.query(AuditLog).order_by(AuditLog.id).yield_per(1000):
        ts = e.ts if e.ts.tzinfo else e.ts.replace(tzinfo=timezone.utc)
        expected = _digest(prev, ts.isoformat(), e.actor, e.action, e.entity, e.entity_id, e.payload)
        if e.prev_hash != prev or e.hash != expected:
            return {"valid": False, "entries_checked": n, "broken_at": e.id}
        prev = e.hash
        n += 1
    return {"valid": True, "entries_checked": n, "last_hash": prev}
