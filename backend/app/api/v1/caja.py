from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse
from sqlalchemy import select

from app.core.audit import audit, snapshot
from app.core.deps import CurrentUser, DbSession, WriterUser
from app.core.pagination import PageParams, page_params, paginate
from app.models import CajaMovimiento, CajaSesion, CategoriaGasto, EstadoSesion, Rol, TipoMovimiento, Usuario
from app.schemas.caja import (
    AperturaIn,
    ArqueoOut,
    CajaActualOut,
    CierreIn,
    MovimientoIn,
    MovimientoOut,
    SesionDetalleOut,
    SesionOut,
    TransferenciaIn,
)
from app.schemas.common import Page
from app.services import caja as svc
from app.services import cierre_caja

router = APIRouter(prefix="/caja", tags=["caja"])


def _detalle(db: DbSession, s: CajaSesion) -> SesionDetalleOut:
    db.flush()
    movs = db.scalars(
        select(CajaMovimiento).where(CajaMovimiento.sesion_id == s.id).order_by(CajaMovimiento.id)
    )
    base = SesionOut.model_validate(s).model_dump()
    return SesionDetalleOut(
        **base,
        resumen=svc.resumen(db, s),
        movimientos=[MovimientoOut.model_validate(m) for m in movs],
        arqueo=[ArqueoOut.model_validate(a) for a in s.arqueo],
    )


def _get_sesion(db: DbSession, sesion_id: int, user: Usuario) -> CajaSesion:
    s = db.get(CajaSesion, sesion_id)
    if s is None or (user.rol == Rol.COBRADOR and s.usuario_id != user.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Caja no encontrada")
    return s


@router.get("/actual", response_model=CajaActualOut)
def actual(db: DbSession, user: CurrentUser) -> dict:
    s = svc.sesion_abierta(db, user.id)
    n, monto = svc.pendientes(db, user.id)
    return {"sesion": _detalle(db, s) if s else None, "pendientes": n, "pendientes_monto": monto}


@router.post("/abrir", response_model=SesionDetalleOut, status_code=status.HTTP_201_CREATED)
def abrir(data: AperturaIn, db: DbSession, user: WriterUser, request: Request) -> SesionDetalleOut:
    s = svc.abrir(db, user, data.monto_inicial)
    audit(db, user=user, accion="ABRIR_CAJA", entidad="caja_sesion", entidad_id=s.id,
          despues={"monto_inicial": data.monto_inicial}, request=request)  # fmt: skip
    db.commit()
    return _detalle(db, s)


@router.post("/movimientos", response_model=MovimientoOut, status_code=status.HTTP_201_CREATED)
def registrar_movimiento(
    data: MovimientoIn, db: DbSession, user: WriterUser, request: Request
) -> CajaMovimiento:
    if data.concepto.value not in ("GASTO", "AJUSTE"):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "Solo se registran gastos o ajustes manuales"
        )
    if data.concepto.value == "GASTO":
        if data.tipo != TipoMovimiento.EGRESO:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Un gasto es siempre un egreso")
        if data.categoria_id is None or db.get(CategoriaGasto, data.categoria_id) is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Seleccione la categoría del gasto")
    if data.concepto.value == "AJUSTE" and user.rol != Rol.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Solo el administrador registra ajustes")
    mov = svc.gasto_o_ajuste(db, user, tipo=data.tipo, concepto=data.concepto, medio=data.medio, monto=data.monto,
                             categoria_id=data.categoria_id, glosa=data.glosa)  # fmt: skip
    audit(db, user=user, accion=f"CAJA_{data.concepto.value}", entidad="caja_movimiento", entidad_id=mov.id,
          despues=snapshot(mov), request=request)  # fmt: skip
    db.commit()
    return mov


@router.post("/transferir", status_code=status.HTTP_204_NO_CONTENT)
def transferir(data: TransferenciaIn, db: DbSession, user: WriterUser, request: Request) -> None:
    svc.transferir(db, user, data.sesion_destino_id, data.monto, data.glosa)
    audit(db, user=user, accion="TRANSFERENCIA_CAJA", entidad="caja_sesion", entidad_id=data.sesion_destino_id,
          despues=data.model_dump(), request=request)  # fmt: skip
    db.commit()


@router.get("/abiertas", response_model=list[SesionOut])
def abiertas(db: DbSession, _: WriterUser) -> list[CajaSesion]:
    return list(db.scalars(select(CajaSesion).where(CajaSesion.estado == EstadoSesion.ABIERTA)))


@router.post("/sesiones/{sesion_id}/cerrar", response_model=SesionDetalleOut)
def cerrar(
    sesion_id: int, data: CierreIn, db: DbSession, user: WriterUser, request: Request
) -> SesionDetalleOut:
    s = db.scalar(select(CajaSesion).where(CajaSesion.id == sesion_id).with_for_update(of=CajaSesion))
    if s is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Caja no encontrada")
    if s.usuario_id != user.id and user.rol not in (Rol.ADMIN, Rol.CAJERO):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Solo el responsable o la oficina pueden cerrar esta caja"
        )
    conteo: dict = {}
    for item in data.denominaciones:
        conteo[item.valor] = conteo.get(item.valor, 0) + item.cantidad
    svc.cerrar(db, s, user, conteo, data.contado_yape, data.contado_plin, data.contado_transferencia,
               data.observacion)  # fmt: skip
    audit(db, user=user, accion="CERRAR_CAJA", entidad="caja_sesion", entidad_id=s.id, despues=snapshot(s),
          request=request)  # fmt: skip
    db.commit()
    return _detalle(db, s)


@router.get("/sesiones", response_model=Page[SesionOut])
def sesiones(
    db: DbSession,
    user: CurrentUser,
    params: Annotated[PageParams, Depends(page_params)],
    usuario_id: int | None = None,
    estado: EstadoSesion | None = None,
    desde: date | None = None,
    hasta: date | None = None,
) -> dict:
    stmt = select(CajaSesion)
    if user.rol == Rol.COBRADOR:
        stmt = stmt.where(CajaSesion.usuario_id == user.id)
    elif usuario_id:
        stmt = stmt.where(CajaSesion.usuario_id == usuario_id)
    if estado:
        stmt = stmt.where(CajaSesion.estado == estado)
    if desde:
        stmt = stmt.where(CajaSesion.fecha >= desde)
    if hasta:
        stmt = stmt.where(CajaSesion.fecha <= hasta)
    items, total = paginate(db, stmt.order_by(CajaSesion.id.desc()), params)
    return {"items": items, "total": total, "page": params.page, "size": params.size}


@router.get("/sesiones/{sesion_id}", response_model=SesionDetalleOut)
def sesion(sesion_id: int, db: DbSession, user: CurrentUser) -> SesionDetalleOut:
    return _detalle(db, _get_sesion(db, sesion_id, user))


@router.get("/sesiones/{sesion_id}/cierre.{fmt}", response_class=Response)
def cierre_pdf(sesion_id: int, fmt: Literal["pdf", "html"], db: DbSession, user: CurrentUser) -> Response:
    s = _get_sesion(db, sesion_id, user)
    html = cierre_caja.html(db, s, _detalle(db, s))
    if fmt == "html":
        return HTMLResponse(html)
    from app.services import pdf

    return Response(pdf.html_to_pdf(html), media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="cierre_caja_{s.id}.pdf"'})  # fmt: skip
