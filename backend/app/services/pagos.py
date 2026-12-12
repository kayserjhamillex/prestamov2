"""Cobranza: previsualizar, registrar (transacción + FOR UPDATE + idempotencia), anular y condonar."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from urllib.parse import quote

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.time import today
from app.domain import finance as fin
from app.models import (
    Condonacion,
    Credito,
    EstadoCuota,
    Pago,
    PagoDetalle,
    Rol,
    SerieComprobante,
    TipoKardex,
    TipoPago,
    Usuario,
)
from app.schemas.pago import PagoCreate, PagoPreviewIn
from app.services import caja as caja_svc
from app.services import creditos as csvc
from app.services import ruta as ruta_svc
from app.services.config_loader import ConfigFinanciera, load_config

DIAS_MAX_OFFLINE = 7
ZERO = Decimal("0")


def _bad(msg: str, code: int = status.HTTP_422_UNPROCESSABLE_ENTITY) -> HTTPException:
    return HTTPException(code, msg)


def fecha_corte(data_fecha: date | None, user: Usuario) -> date:
    hoy = today()
    if data_fecha is None or data_fecha == hoy:
        return hoy
    if data_fecha > hoy:
        raise _bad("La fecha del pago no puede ser futura")
    if user.rol != Rol.ADMIN and (hoy - data_fecha).days > DIAS_MAX_OFFLINE:
        raise _bad(f"Solo el administrador puede registrar pagos de hace más de {DIAS_MAX_OFFLINE} días")
    return data_fecha


def _simular(credito: Credito, data: PagoPreviewIn, corte: date, cfg: ConfigFinanciera):
    """Ejecuta el dominio sobre una copia del estado. Devuelve (estados_mutados, resultado)."""
    if credito.estado not in csvc.ACTIVOS:
        raise _bad(
            f"El crédito está {credito.estado.value.lower()}; no admite pagos", status.HTTP_409_CONFLICT
        )
    est = csvc.to_estado(credito.cuotas)
    try:
        if data.cancelacion_total:
            res = fin.aplicar_cancelacion_total(
                est, corte, cfg.tramos, cfg.anticipado_descuento, cfg.anticipado_habilitado, cfg.gracia
            )
            if data.monto is not None and data.monto != res.monto:
                raise _bad(f"El monto para cancelar es S/ {res.monto}")
        else:
            res = fin.aplicar_pago(est, data.monto, corte, cfg.tramos, cfg.gracia)
    except fin.FinanceError as e:
        raise _bad(str(e)) from None
    return est, res


def _descuentos_por_cuota(antes: list[fin.CuotaEstado], despues: list[fin.CuotaEstado]) -> dict[int, Decimal]:
    prev = {e.id: e.interes_descontado for e in antes}
    return {e.id: e.interes_descontado - prev[e.id] for e in despues if e.interes_descontado != prev[e.id]}


def previsualizar(db: Session, credito: Credito, data: PagoPreviewIn, user: Usuario) -> dict:
    cfg = load_config(db)
    corte = fecha_corte(data.fecha, user)
    antes = csvc.to_estado(credito.cuotas)
    deuda = fin.deuda_total(antes, corte, cfg.tramos, cfg.gracia)
    est, res = _simular(credito, data, corte, cfg)
    desc = _descuentos_por_cuota(antes, est)
    detalle_ids = {a.cuota_id for a in res.detalle} | set(desc)
    by_id = {e.id: e for e in est}
    aplic = {a.cuota_id: a for a in res.detalle}
    detalle = []
    for cid in sorted(detalle_ids, key=lambda i: by_id[i].numero):
        a = aplic.get(cid)
        detalle.append({
            "numero": by_id[cid].numero,
            "mora": a.mora if a else ZERO,
            "interes": a.interes if a else ZERO,
            "capital": a.capital if a else ZERO,
            "descuento": desc.get(cid, ZERO),
            "completo_cuota": by_id[cid].pagada and not next(x for x in antes if x.id == cid).pagada,
        })  # fmt: skip
    return {
        "fecha": corte,
        "monto": res.monto,
        "mora": res.mora,
        "interes": res.interes,
        "capital": res.capital,
        "descuento": res.descuento,
        "saldo_anterior": sum((e.saldo for e in antes), ZERO),
        "saldo_nuevo": sum((e.saldo for e in est), ZERO),
        "deuda_total": deuda,
        "cuotas_restantes": sum(1 for e in est if not e.pagada),
        "detalle": detalle,
    }


def _siguiente_numero(db: Session, tipo: str = "RECIBO_PAGO") -> tuple[str, int]:
    serie = db.scalar(
        select(SerieComprobante)
        .where(SerieComprobante.tipo == tipo, SerieComprobante.activo.is_(True))
        .order_by(SerieComprobante.id)
        .limit(1)
        .with_for_update()
    )
    if serie is None:
        raise _bad("No hay una serie activa para recibos de pago (Configuración → Series)")
    serie.correlativo += 1
    return serie.serie, serie.correlativo


def registrar_pago(db: Session, credito: Credito, data: PagoCreate, user: Usuario) -> tuple[Pago, bool]:
    """Debe llamarse con el crédito bloqueado (SELECT … FOR UPDATE). Devuelve (pago, creado)."""
    previo = db.scalar(select(Pago).where(Pago.idempotency_key == data.idempotency_key))
    if previo is not None:
        if previo.credito_id != credito.id:
            raise _bad("Clave de idempotencia usada en otro crédito", status.HTTP_409_CONFLICT)
        return previo, False

    cfg = load_config(db)
    corte = fecha_corte(data.fecha, user)
    antes = csvc.to_estado(credito.cuotas)
    esperado_hoy = sum((e.saldo for e in antes if e.fecha <= corte), ZERO) + sum(
        (e.mora_pend(corte, cfg.tramos, cfg.gracia) for e in antes), ZERO
    )
    est, res = _simular(credito, data, corte, cfg)
    desc = _descuentos_por_cuota(antes, est)
    saldo_ant = sum((e.saldo for e in antes), ZERO)
    serie, numero = _siguiente_numero(db)
    by_id = {e.id: e for e in est}
    aplic = {a.cuota_id: a for a in res.detalle}
    pago = Pago(
        serie=serie,
        numero=numero,
        credito_id=credito.id,
        tipo=TipoPago.CANCELACION_TOTAL if data.cancelacion_total else TipoPago.NORMAL,
        fecha_corte=corte,
        monto=res.monto,
        medio=data.medio,
        num_operacion=(data.num_operacion or "").strip() or None,
        aplicado_mora=res.mora,
        aplicado_interes=res.interes,
        aplicado_capital=res.capital,
        descuento=res.descuento,
        saldo_anterior=saldo_ant,
        saldo_nuevo=sum((e.saldo for e in est), ZERO),
        cuotas_restantes=sum(1 for e in est if not e.pagada),
        cobrador_id=user.id,
        idempotency_key=data.idempotency_key,
        lat=data.lat,
        lng=data.lng,
        observacion=data.observacion,
        detalle=[
            PagoDetalle(
                cuota_id=cid,
                numero=by_id[cid].numero,
                mora=aplic[cid].mora if cid in aplic else ZERO,
                interes=aplic[cid].interes if cid in aplic else ZERO,
                capital=aplic[cid].capital if cid in aplic else ZERO,
                descuento=desc.get(cid, ZERO),
                completo_cuota=by_id[cid].pagada and not next(x for x in antes if x.id == cid).pagada,
            )
            for cid in sorted(set(aplic) | set(desc), key=lambda i: by_id[i].numero)
        ],
    )
    db.add(pago)
    try:
        db.flush()
    except IntegrityError:  # carrera con la misma idempotency_key
        db.rollback()
        previo = db.scalar(select(Pago).where(Pago.idempotency_key == data.idempotency_key))
        if previo is None:
            raise
        return previo, False

    csvc.volcar_estado(credito.cuotas, est)
    caja_svc.registrar_cobro(db, pago)
    ruta_svc.resolver_promesas(db, credito.id, corte)
    if data.registrar_visita:
        ruta_svc.visita_por_pago(db, pago, credito, esperado_hoy, user)
    if res.descuento > 0:
        csvc.registrar_kardex(db, credito, TipoKardex.DESCUENTO, abono=res.descuento, usuario=user,
                              pago_id=pago.id, glosa=f"Descuento por cancelación anticipada {pago.comprobante}")  # fmt: skip
    csvc.registrar_kardex(
        db, credito, TipoKardex.PAGO, abono=res.capital + res.interes, usuario=user, pago_id=pago.id,
        glosa=f"{pago.comprobante} {data.medio.value}: S/ {res.monto}"
        + (f" (mora S/ {res.mora})" if res.mora else ""),
    )  # fmt: skip
    csvc.refrescar_estado(credito, max(corte, today()))
    return pago, True


def anular_pago(db: Session, pago: Pago, credito: Credito, motivo: str, admin: Usuario) -> None:
    """Revierte exactamente lo aplicado. Solo el último pago vigente del crédito."""
    if pago.anulado:
        raise _bad("El pago ya está anulado", status.HTTP_409_CONFLICT)
    ultimo = db.scalar(
        select(Pago.id)
        .where(Pago.credito_id == credito.id, Pago.anulado.is_(False))
        .order_by(Pago.id.desc())
        .limit(1)
    )
    if ultimo != pago.id:
        raise _bad("Solo se puede anular el último pago vigente del crédito. Anule primero los posteriores.",
                   status.HTTP_409_CONFLICT)  # fmt: skip
    if credito.estado == fin.EstadoCredito.REFINANCIADO or credito.estado == fin.EstadoCredito.CASTIGADO:
        raise _bad("El crédito ya fue refinanciado o castigado", status.HTTP_409_CONFLICT)

    cuotas = {c.id: c for c in credito.cuotas}
    for d in pago.detalle:
        c = cuotas[d.cuota_id]
        c.mora_pagada -= d.mora
        c.interes_pagado -= d.interes
        c.capital_pagado -= d.capital
        c.interes_descontado -= d.descuento
        if c.saldo > 0:
            c.fecha_pago = None
            c.estado = (
                EstadoCuota.PARCIAL if c.capital_pagado + c.interes_pagado > 0 else EstadoCuota.PENDIENTE
            )
    caja_svc.revertir_cobro(db, pago)
    pago.anulado = True
    pago.anulado_por = admin.id
    pago.anulado_at = datetime.now(UTC)
    pago.motivo_anulacion = motivo
    revertido = pago.aplicado_capital + pago.aplicado_interes + pago.descuento
    csvc.registrar_kardex(db, credito, TipoKardex.ANULACION, cargo=revertido, usuario=admin, pago_id=pago.id,
                          glosa=f"Anulación {pago.comprobante}: {motivo}")  # fmt: skip
    if credito.estado == fin.EstadoCredito.CANCELADO:
        credito.estado = fin.EstadoCredito.VIGENTE
        credito.cerrado_at = None
    csvc.refrescar_estado(credito)


def condonar_mora(
    db: Session, credito: Credito, monto: Decimal | None, motivo: str, admin: Usuario
) -> tuple[Decimal, list[int]]:
    if credito.estado not in csvc.ACTIVOS:
        raise _bad("Solo se condona mora de créditos activos", status.HTTP_409_CONFLICT)
    cfg = load_config(db)
    hoy = today()
    est = {e.id: e for e in csvc.to_estado(credito.cuotas)}
    pendientes = [(c, est[c.id].mora_pend(hoy, cfg.tramos, cfg.gracia)) for c in credito.cuotas]
    total_pend = sum((m for _, m in pendientes), ZERO)
    if total_pend <= 0:
        raise _bad("El crédito no tiene mora pendiente")
    restante = total_pend if monto is None else monto
    if restante > total_pend:
        raise _bad(f"La mora pendiente es S/ {total_pend}")
    cuotas: list[int] = []
    total = ZERO
    for c, m in pendientes:
        if restante <= 0:
            break
        x = min(m, restante)
        if x <= 0:
            continue
        c.mora_condonada += x
        db.add(Condonacion(credito_id=credito.id, cuota_id=c.id, monto=x, motivo=motivo, usuario_id=admin.id))
        cuotas.append(c.numero)
        total += x
        restante -= x
    csvc.registrar_kardex(db, credito, TipoKardex.CONDONACION, usuario=admin,
                          glosa=f"Condonación de mora S/ {total} (cuotas {', '.join(map(str, cuotas))}): {motivo}")  # fmt: skip
    return total, cuotas


# ----------------------------------------------------------------- presentación
def comprobante_publico_url(pago: Pago) -> str:
    return f"{settings.PUBLIC_BASE_URL.rstrip('/')}/api/v1/public/comprobante/{pago.token_publico}.pdf"


def whatsapp_url(pago: Pago) -> str | None:
    cel = pago.credito.cliente.celular
    if not cel:
        return None
    texto = (
        f"*Comprobante {pago.comprobante}*\n"
        f"Crédito {pago.credito.codigo}\n"
        f"Pago: S/ {pago.monto:,.2f} ({pago.medio.value.lower()})\n"
        f"Saldo anterior: S/ {pago.saldo_anterior:,.2f}\n"
        f"Saldo actual: S/ {pago.saldo_nuevo:,.2f}\n"
        f"Cuotas restantes: {pago.cuotas_restantes}\n"
        f"Ver comprobante: {comprobante_publico_url(pago)}"
    )
    if pago.anulado:
        texto = f"*ANULADO* {texto}"
    return f"https://wa.me/51{cel}?text={quote(texto)}"


def to_out(pago: Pago) -> dict:
    from app.schemas.pago import PagoOut

    out = PagoOut.model_validate(pago)
    out.cliente_nombre = pago.credito.cliente.nombre_completo
    out.cliente_celular = pago.credito.cliente.celular
    out.whatsapp_url = whatsapp_url(pago)
    out.comprobante_url = comprobante_publico_url(pago)
    return out


def rango_dia(d: date) -> tuple[datetime, datetime]:
    from app.core.time import TZ

    ini = datetime(d.year, d.month, d.day, tzinfo=TZ)
    return ini, ini + timedelta(days=1)
