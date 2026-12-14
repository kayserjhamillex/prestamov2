from base64 import b64decode
from binascii import Error as Base64Error
from datetime import date
from io import BytesIO
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from PIL import Image
from sqlalchemy import or_, select

from app.api.v1.creditos import get_credito_visible, scope_creditos
from app.core.audit import audit
from app.core.config import settings
from app.core.deps import AdminUser, CurrentUser, DbSession, WriterUser
from app.core.pagination import PageParams, page_params, paginate
from app.core.uploads import image_extension
from app.models import Cliente, Credito, MedioPago, Pago, Usuario
from app.schemas.common import Page
from app.schemas.pago import (
    AnulacionIn,
    CondonacionIn,
    CondonacionOut,
    PagoCreate,
    PagoOut,
    PagoPreviewIn,
    PagoPreviewOut,
)
from app.services import comprobantes
from app.services import pagos as svc

router = APIRouter(prefix="/pagos", tags=["pagos"])


def _snap(p: Pago) -> dict:
    return {"comprobante": p.comprobante, "credito": p.credito.codigo, "monto": p.monto, "medio": p.medio,
            "mora": p.aplicado_mora, "interes": p.aplicado_interes, "capital": p.aplicado_capital,
            "descuento": p.descuento, "saldo_anterior": p.saldo_anterior, "saldo_nuevo": p.saldo_nuevo,
            "anulado": p.anulado}  # fmt: skip


def _imagen_pago(encoded: str) -> tuple[str, bytes]:
    max_mb = min(settings.MAX_UPLOAD_MB, 5)
    max_bytes = max_mb * 1024 * 1024
    if len(encoded) > 4 * ((max_bytes + 2) // 3):
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"La imagen supera {max_mb} MB")
    try:
        raw = b64decode(encoded, validate=True)
    except (Base64Error, ValueError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Evidencia de imagen inválida") from exc
    extension = image_extension(raw, max_mb)
    media_type = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}[extension]
    try:
        with Image.open(BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as image:
            image.verify()
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Evidencia de imagen inválida") from exc
    return media_type, raw


def get_pago_visible(db: DbSession, pago_id: int, user: Usuario) -> Pago:
    pago = db.get(Pago, pago_id)
    if pago is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pago no encontrado")
    get_credito_visible(db, pago.credito_id, user)  # aplica alcance del cobrador
    return pago


@router.post("/previsualizar", response_model=PagoPreviewOut)
def previsualizar(data: PagoPreviewIn, db: DbSession, user: WriterUser) -> dict:
    credito = get_credito_visible(db, data.credito_id, user)
    return svc.previsualizar(db, credito, data, user)


@router.post("", response_model=PagoOut, status_code=status.HTTP_201_CREATED)
def registrar(
    data: PagoCreate, db: DbSession, user: WriterUser, request: Request, response: Response
) -> PagoOut:
    # Transacción única con bloqueo de fila del crédito: dos cobros simultáneos se serializan.
    credito = get_credito_visible(db, data.credito_id, user, lock=True)
    pago, creado = svc.registrar_pago(db, credito, data, user)
    if not creado:
        db.rollback()
        response.status_code = status.HTTP_200_OK  # reintento idempotente (p. ej. sincronización offline)
        return svc.to_out(pago)
    if data.evidencia_base64 is not None:
        pago.evidencia_tipo, pago.evidencia_imagen = _imagen_pago(data.evidencia_base64)
    audit(db, user=user, accion="REGISTRAR_PAGO", entidad="pago", entidad_id=pago.id,
          despues={**_snap(pago), "tiene_evidencia": pago.tiene_evidencia}, request=request)  # fmt: skip
    db.commit()
    return svc.to_out(pago)


@router.get("", response_model=Page[PagoOut])
def listar(
    db: DbSession,
    user: CurrentUser,
    params: Annotated[PageParams, Depends(page_params)],
    q: str | None = None,
    desde: date | None = None,
    hasta: date | None = None,
    cobrador_id: int | None = None,
    zona_id: int | None = None,
    medio: MedioPago | None = None,
    anulado: bool | None = None,
    credito_id: int | None = None,
) -> dict:
    stmt = scope_creditos(select(Pago).join(Pago.credito).join(Credito.cliente), user)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Cliente.apellidos.ilike(like), Cliente.nombres.ilike(like),
                              Cliente.dni.startswith(q.strip(), autoescape=True), Credito.codigo.ilike(like)))  # fmt: skip
    if desde:
        stmt = stmt.where(Pago.fecha_hora >= svc.rango_dia(desde)[0])
    if hasta:
        stmt = stmt.where(Pago.fecha_hora < svc.rango_dia(hasta)[1])
    if cobrador_id:
        stmt = stmt.where(Pago.cobrador_id == cobrador_id)
    if zona_id:
        stmt = stmt.where(Cliente.zona_id == zona_id)
    if medio:
        stmt = stmt.where(Pago.medio == medio)
    if anulado is not None:
        stmt = stmt.where(Pago.anulado == anulado)
    if credito_id:
        stmt = stmt.where(Pago.credito_id == credito_id)
    items, total = paginate(db, stmt.order_by(Pago.id.desc()), params)
    return {"items": [svc.to_out(p) for p in items], "total": total, "page": params.page, "size": params.size}


@router.get("/{pago_id}", response_model=PagoOut)
def detalle(pago_id: int, db: DbSession, user: CurrentUser) -> PagoOut:
    return svc.to_out(get_pago_visible(db, pago_id, user))


@router.get("/{pago_id}/evidencia", response_class=Response)
def evidencia(pago_id: int, db: DbSession, user: CurrentUser) -> Response:
    pago = get_pago_visible(db, pago_id, user)
    if not pago.tiene_evidencia:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "El pago no tiene evidencia")
    return Response(
        pago.evidencia_imagen,
        media_type=pago.evidencia_tipo,
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.post("/{pago_id}/anular", response_model=PagoOut)
def anular(pago_id: int, data: AnulacionIn, db: DbSession, admin: AdminUser, request: Request) -> PagoOut:
    pago = get_pago_visible(db, pago_id, admin)
    credito = get_credito_visible(db, pago.credito_id, admin, lock=True)
    antes = _snap(pago)
    svc.anular_pago(db, pago, credito, data.motivo, admin)
    audit(db, user=admin, accion="ANULAR_PAGO", entidad="pago", entidad_id=pago.id, antes=antes,
          despues={**_snap(pago), "motivo": data.motivo}, request=request)  # fmt: skip
    db.commit()
    return svc.to_out(pago)


@router.get("/{pago_id}/comprobante.{fmt}", response_class=Response)
def comprobante(
    pago_id: int,
    fmt: Literal["pdf", "html"],
    db: DbSession,
    user: CurrentUser,
    formato: Literal["ticket80", "ticket58", "a4"] = "ticket80",
) -> Response:
    pago = get_pago_visible(db, pago_id, user)
    return comprobantes.respuesta(db, pago, formato, fmt)


# ---- acciones sobre el crédito ----
creditos_router = APIRouter(prefix="/creditos", tags=["créditos"])


@creditos_router.get("/{credito_id}/pagos", response_model=list[PagoOut])
def pagos_credito(credito_id: int, db: DbSession, user: CurrentUser) -> list[PagoOut]:
    get_credito_visible(db, credito_id, user)
    pagos = db.scalars(select(Pago).where(Pago.credito_id == credito_id).order_by(Pago.id.desc()))
    return [svc.to_out(p) for p in pagos]


@creditos_router.post("/{credito_id}/condonar", response_model=CondonacionOut)
def condonar(credito_id: int, data: CondonacionIn, db: DbSession, admin: AdminUser, request: Request) -> dict:
    credito = get_credito_visible(db, credito_id, admin, lock=True)
    total, cuotas = svc.condonar_mora(db, credito, data.monto, data.motivo, admin)
    audit(db, user=admin, accion="CONDONAR_MORA", entidad="credito", entidad_id=credito.id,
          despues={"monto": total, "cuotas": cuotas, "motivo": data.motivo}, request=request)  # fmt: skip
    db.commit()
    return {"monto": total, "cuotas": cuotas}
