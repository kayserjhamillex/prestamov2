from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.database import SessionLocal
from app.models import Empresa

app = FastAPI(
    title=f"{settings.APP_NAME} API",
    version="1.0.0",
    description="Sistema de créditos diarios: clientes, créditos, cobranza, caja y reportes.",
    docs_url=None if settings.is_production else "/api/docs",
    redoc_url=None,
    openapi_url=None if settings.is_production else "/api/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.get("/api/health", tags=["sistema"])
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/v1/public/logo", tags=["sistema"])
def public_logo() -> FileResponse:
    """Logo de la empresa (público: se usa en comprobantes y login)."""
    with SessionLocal() as db:
        emp = db.get(Empresa, 1)
        rel = emp.logo_path if emp else None
    if not rel:
        raise HTTPException(404, "Sin logo")
    base = Path(settings.UPLOAD_DIR).resolve()
    path = (base / rel).resolve()
    if base not in path.parents or not path.is_file():
        raise HTTPException(404, "Sin logo")
    return FileResponse(path)
