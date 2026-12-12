from fastapi import APIRouter

from app.api.v1 import (
    auth,
    caja,
    clientes,
    configuracion,
    creditos,
    importacion,
    pagos,
    public,
    reportes,
    ruta,
    usuarios,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(usuarios.router)
api_router.include_router(configuracion.router)
api_router.include_router(clientes.router)
api_router.include_router(creditos.router)
api_router.include_router(creditos.clientes_router)
api_router.include_router(public.router)
api_router.include_router(pagos.router)
api_router.include_router(pagos.creditos_router)
api_router.include_router(caja.router)
api_router.include_router(ruta.router)
api_router.include_router(reportes.router)
api_router.include_router(reportes.alertas_router)
api_router.include_router(importacion.router)
