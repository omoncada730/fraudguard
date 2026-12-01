"""Cliente HTTP del front hacia la API FastAPI (el front no accede a la BD directamente)."""
from __future__ import annotations

import os

import httpx
from flask import session

API_URL = os.getenv("FG_API_URL", "http://127.0.0.1:8010").rstrip("/") + "/api/v1"


class ApiError(Exception):
    def __init__(self, status: int, detail):
        self.status = status
        if isinstance(detail, list):  # errores de validación de Pydantic
            detail = "; ".join(f"{'.'.join(map(str, d.get('loc', [])[1:]))}: {d.get('msg')}" for d in detail)
        self.detail = str(detail)
        super().__init__(self.detail)


def _headers() -> dict:
    tok = session.get("token")
    return {"Authorization": f"Bearer {tok}"} if tok else {}


def request(method: str, path: str, timeout: float = 600, **kw):
    try:
        r = httpx.request(method, API_URL + path, headers=_headers(), timeout=timeout, **kw)
    except httpx.ConnectError:
        raise ApiError(503, f"No se pudo conectar con la API en {API_URL}. ¿Está corriendo el backend?")
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail", r.text)
        except Exception:
            detail = r.text
        raise ApiError(r.status_code, detail)
    return r.json() if r.content else None


def get(path, **kw):
    return request("GET", path, **kw)


def post(path, **kw):
    return request("POST", path, **kw)
