from datetime import UTC, date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.v1.clientes import get_cliente_visible
from app.core.audit import audit, snapshot
from app.core.deps import AdminUser, CurrentUser, DbSession, StaffUser
from app.core.pagination import PageParams, page_params, paginate
from app.core.time import today
from app.domain import finance as fin
from app.models import Cliente, Credito, Frecuencia, Kardex, Rol, TipoKardex, Usuario, usuario_zonas
from app.schemas.common import Page
from app.schemas.credito import (
    CreditoCreate,
    CreditoListItem,
    CreditoOut,
    CuotaOut,
    KardexOut,
    LiquidacionOut,
    MotivoIn,
    SimulacionIn,
    SimulacionOut,
)
from app.services import creditos as svc
from app.services import documentos, pdf
from app.services.config_loader import load_config

router = APIRouter(prefix="/creditos", tags=["créditos"])


def scope_creditos(stmt, user: Usuario):
    if user.rol != Rol.COBRADOR:
        return stmt
    zonas = select(usuario_zonas.c.zona_id).where(usuario_zonas.c.usuario_id == user.id)
    clientes = select(Cliente.id).where(or_(Cliente.cobrador_id == user.id, Cliente.zona_id.in_(zonas)))
    return stmt.where(or_(Credito.cobrador_id == user.id, Credito.cliente_id.in_(clientes)))


def get_credito_visible(db: Session, credito_id: int, user: Usuario, *, lock: bool = False) -> Credito:
    stmt = scope_creditos(select(Credito).where(Credito.id == credito_id), user)
    if lock:
        stmt = stmt.with_for_update(of=Credito)
    credito = db.scalar(stmt)
    if credito is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Crédito no encontrado")
    return credito


def _detalle(db: Session, c: Credito) -> CreditoOut:
    cfg = load_config(db)
    hoy = today()
    out = CreditoOut.model_validate(c)
    estados = svc.to_estado(c.cuotas)
    by_id = {e.id: e for e in estados}
    mora = fin.moras_pendientes(estados, hoy, cfg.mora)
    cuotas = []
    for q in c.cuotas:
        e = by_id[q.id]
        item = CuotaOut.model_validate(q)
        item.dias_atraso = e.dias_atraso(hoy)
        item.mora_pendiente = mora[q.id]
        cuotas.append(item)
    out.cuotas = cuotas
    out.mora_pendiente = sum((q.mora_pendiente for q in cuotas), out.mora_pendiente)
    out.supera_tope_tea = (c.tea or 0) > cfg.tope_tea
    return out


@router.post("/simular", response_model=SimulacionOut)
def simular(data: SimulacionIn, db: DbSession, user: CurrentUser) -> SimulacionOut:
    return svc.simular(db, data, user)[0]


@router.post("", response_model=CreditoOut, status_code=status.HTTP_201_CREATED)
def crear(data: CreditoCreate, db: DbSession, user: StaffUser, request: Request) -> CreditoOut:
    credito = svc.crear_credito(db, data, user)
    audit(db, user=user, accion="CREAR_CREDITO", entidad="credito", entidad_id=credito.id,
          despues=snapshot(credito), request=request)  # fmt: skip
    if credito.credito_origen_id:
        audit(db, user=user, accion="REFINANCIAR", entidad="credito", entidad_id=credito.credito_origen_id,
              despues={"nuevo_credito": credito.codigo, "saldo_cancelado": credito.saldo_refinanciado},
              request=request)  # fmt: skip
    db.commit()
    db.refresh(credito)
    return _detalle(db, credito)


@router.get("", response_model=Page[CreditoListItem])
def listar(
    db: DbSession,
    user: CurrentUser,
    params: Annotated[PageParams, Depends(page_params)],
    q: str | None = None,
    estado: fin.EstadoCredito | None = None,
    activos: bool | None = None,
    cliente_id: int | None = None,
    cobrador_id: int | None = None,
    zona_id: int | None = None,
    frecuencia: Frecuencia | None = None,
    desde: date | None = None,
    hasta: date | None = None,
    orden: Literal["reciente", "atraso", "cliente"] = "reciente",
) -> dict:
    svc.asegurar_estados_hoy(db)
    stmt = scope_creditos(select(Credito).join(Credito.cliente), user)
    if q:
        q = q.strip()
        like = f"%{q}%"
        stmt = stmt.where(
            or_(Credito.codigo.ilike(like), Cliente.dni.startswith(q, autoescape=True), Cliente.apellidos.ilike(like),
                Cliente.nombres.ilike(like))
        )  # fmt: skip
    if estado:
        stmt = stmt.where(Credito.estado == estado)
    if activos:
        stmt = stmt.where(Credito.estado.in_(svc.ACTIVOS))
    if cliente_id:
        stmt = stmt.where(Credito.cliente_id == cliente_id)
    if cobrador_id:
        stmt = stmt.where(Credito.cobrador_id == cobrador_id)
    if zona_id:
        stmt = stmt.where(Cliente.zona_id == zona_id)
    if frecuencia:
        stmt = stmt.where(Credito.frecuencia == frecuencia)
    if desde:
        stmt = stmt.where(Credito.fecha_desembolso >= desde)
    if hasta:
        stmt = stmt.where(Credito.fecha_desembolso <= hasta)
    order = {
        "reciente": (Credito.fecha_desembolso.desc(), Credito.id.desc()),
        "atraso": (Credito.dias_atraso.desc(), Credito.id),
        "cliente": (Cliente.apellidos, Cliente.nombres),
    }[orden]
    items, total = paginate(db, stmt.order_by(*order), params)
    return {"items": items, "total": total, "page": params.page, "size": params.size}


@router.get("/{credito_id}", response_model=CreditoOut)
def detalle(credito_id: int, db: DbSession, user: CurrentUser) -> CreditoOut:
    svc.asegurar_estados_hoy(db)
    return _detalle(db, get_credito_visible(db, credito_id, user))


@router.get("/{credito_id}/liquidacion", response_model=LiquidacionOut)
def liquidacion(credito_id: int, db: DbSession, user: CurrentUser, fecha: date | None = None) -> dict:
    c = get_credito_visible(db, credito_id, user)
    cfg = load_config(db)
    corte = fecha or today()
    est = svc.to_estado(c.cuotas)
    liq = fin.liquidacion_anticipada(
        est, corte, cfg.mora, cfg.anticipado_descuento, cfg.anticipado_habilitado
    )
    return {"fecha": corte, "mora": liq.mora, "capital": liq.capital, "interes": liq.interes,
            "descuento": liq.descuento, "total": liq.total,
            "deuda_sin_descuento": liq.total + liq.descuento}  # fmt: skip


@router.get("/{credito_id}/kardex", response_model=list[KardexOut])
def kardex(credito_id: int, db: DbSession, user: CurrentUser) -> list[Kardex]:
    get_credito_visible(db, credito_id, user)
    return list(db.scalars(select(Kardex).where(Kardex.credito_id == credito_id).order_by(Kardex.id)))


@router.post("/{credito_id}/castigar", response_model=CreditoOut)
def castigar(
    credito_id: int, data: MotivoIn, db: DbSession, admin: AdminUser, request: Request
) -> CreditoOut:
    c = get_credito_visible(db, credito_id, admin, lock=True)
    if c.estado not in svc.ACTIVOS:
        raise HTTPException(status.HTTP_409_CONFLICT, "Solo se castigan créditos activos")
    antes = snapshot(c)
    saldo = c.saldo
    c.estado = fin.EstadoCredito.CASTIGADO
    c.cerrado_at = datetime.now(UTC)
    svc.registrar_kardex(
        db, c, TipoKardex.CASTIGO, abono=saldo, usuario=admin, glosa=f"Castigo: {data.motivo}"
    )
    audit(db, user=admin, accion="CASTIGAR", entidad="credito", entidad_id=c.id, antes=antes,
          despues={**snapshot(c), "motivo": data.motivo, "saldo_castigado": saldo}, request=request)  # fmt: skip
    db.commit()
    return _detalle(db, c)


@router.get("/{credito_id}/{doc}.{fmt}", response_class=Response)
def documento(
    credito_id: int,
    doc: Literal["cronograma", "contrato"],
    fmt: Literal["pdf", "html"],
    db: DbSession,
    user: CurrentUser,
) -> Response:
    c = get_credito_visible(db, credito_id, user)
    html = documentos.cronograma_html(db, c) if doc == "cronograma" else documentos.contrato_html(db, c)
    if fmt == "html":
        return HTMLResponse(html)
    return Response(
        pdf.html_to_pdf(html),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{doc}_{c.codigo}.pdf"'},
    )


# Historial de créditos de un cliente (usa el alcance del cliente)
clientes_router = APIRouter(prefix="/clientes", tags=["clientes"])


@clientes_router.get("/{cliente_id}/creditos", response_model=list[CreditoListItem])
def creditos_cliente(cliente_id: int, db: DbSession, user: CurrentUser) -> list[Credito]:
    get_cliente_visible(db, cliente_id, user)
    return list(
        db.scalars(select(Credito).where(Credito.cliente_id == cliente_id).order_by(Credito.id.desc()))
    )
