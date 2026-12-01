"""FraudGuard API (FastAPI). Documentación OpenAPI en /docs (RNF-09)."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from .db import init_db
from .routers import alerts, auth, datasets, models, monitoring, scoring


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="FraudGuard API",
    version="0.1.0",
    description="Prototipo de detección de fraude bancario con aprendizaje automático e IA explicable "
                "(Anteproyecto UNAB · ACIF3001). Ingesta, entrenamiento, puntuación, alertas, SHAP, deriva y auditoría.",
    lifespan=lifespan,
)

API = "/api/v1"
for r in (auth.router, datasets.router, models.router, scoring.router, alerts.router, monitoring.router):
    app.include_router(r, prefix=API)


@app.get("/health", tags=["salud"])
def health():
    return {"status": "ok"}
