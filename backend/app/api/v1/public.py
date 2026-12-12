"""Endpoints públicos (sin login): verificación por QR. Exponen el mínimo de datos."""

from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from app.core.deps import DbSession
from app.domain.finance import EstadoCredito
from app.models import Credito, Empresa

router = APIRouter(prefix="/public", tags=["público"])


class VerificacionCredito(BaseModel):
    empresa: str
    codigo: str | None
    cliente: str
    fecha_desembolso: date
    n_cuotas: int
    cuotas_pagadas: int
    estado: EstadoCredito


def _iniciales(nombre: str) -> str:
    partes = nombre.split()
    if not partes:
        return ""
    return partes[0] + " " + " ".join(p[0] + "." for p in partes[1:])


@router.get("/verificar/credito/{token}", response_model=VerificacionCredito)
def verificar_credito(token: str, db: DbSession) -> VerificacionCredito:
    c = db.scalar(select(Credito).where(Credito.token_publico == token)) if len(token) == 32 else None
    if c is None:
        raise HTTPException(404, "Documento no encontrado")
    emp = db.get(Empresa, 1)
    return VerificacionCredito(
        empresa=(emp.nombre_comercial or emp.razon_social) if emp else "",
        codigo=c.codigo,
        cliente=_iniciales(c.cliente.nombre_completo),
        fecha_desembolso=c.fecha_desembolso,
        n_cuotas=c.n_cuotas,
        cuotas_pagadas=c.cuotas_pagadas,
        estado=c.estado,
    )
