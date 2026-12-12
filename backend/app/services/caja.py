"""Caja: apertura, movimientos, transferencias, esperado del sistema y arqueo de cierre."""

from datetime import UTC, datetime
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import case, func, select, update
from sqlalchemy.orm import Session

from app.core.time import today
from app.models import (
    ArqueoDetalle,
    Caja,
    CajaMovimiento,
    CajaSesion,
    ConceptoMovimiento,
    Credito,
    Denominacion,
    EstadoSesion,
    MedioPago,
    Pago,
    Rol,
    TipoCaja,
    TipoMovimiento,
    Usuario,
)

ZERO = Decimal("0")
DIGITALES = (MedioPago.YAPE, MedioPago.PLIN, MedioPago.TRANSFERENCIA)


def _err(msg: str, code: int = status.HTTP_409_CONFLICT) -> HTTPException:
    return HTTPException(code, msg)


def sesion_abierta(db: Session, usuario_id: int, *, lock: bool = False) -> CajaSesion | None:
    stmt = select(CajaSesion).where(
        CajaSesion.usuario_id == usuario_id, CajaSesion.estado == EstadoSesion.ABIERTA
    )
    if lock:
        stmt = stmt.with_for_update(of=CajaSesion)
    return db.scalar(stmt)


def _caja_de(db: Session, user: Usuario) -> Caja:
    caja = db.scalar(select(Caja).where(Caja.usuario_id == user.id))
    if caja is None:
        caja = Caja(
            nombre=f"Caja de {user.nombre}",
            tipo=TipoCaja.COBRADOR if user.rol == Rol.COBRADOR else TipoCaja.OFICINA,
            usuario_id=user.id,
        )
        db.add(caja)
        db.flush()
    return caja


def movimiento(
    db: Session,
    usuario_id: int,
    tipo: TipoMovimiento,
    concepto: ConceptoMovimiento,
    medio: MedioPago,
    monto: Decimal,
    *,
    sesion: CajaSesion | None = None,
    usar_sesion_abierta: bool = True,
    **kw,
) -> CajaMovimiento:
    """Registra un movimiento en la sesión indicada o en la abierta del usuario (o pendiente)."""
    if sesion is None and usar_sesion_abierta:
        # FOR UPDATE: serializa con el cierre; si la caja se cerró mientras tanto, queda pendiente.
        sesion = sesion_abierta(db, usuario_id, lock=True)
    mov = CajaMovimiento(
        sesion_id=sesion.id if sesion else None,
        usuario_id=usuario_id,
        tipo=tipo,
        concepto=concepto,
        medio=medio,
        monto=monto,
        **kw,
    )
    db.add(mov)
    db.flush()
    return mov


# ----------------------------------------------------------------- integración con créditos y pagos
def registrar_desembolso(db: Session, credito: Credito, user: Usuario) -> None:
    if credito.monto_entregado <= 0:
        return
    movimiento(db, user.id, TipoMovimiento.EGRESO, ConceptoMovimiento.DESEMBOLSO, credito.medio_desembolso,
               credito.monto_entregado, credito_id=credito.id,
               glosa=f"Desembolso {credito.codigo} · {credito.cliente.nombre_completo}")  # fmt: skip


def registrar_cobro(db: Session, pago: Pago) -> None:
    mov = movimiento(db, pago.cobrador_id, TipoMovimiento.INGRESO, ConceptoMovimiento.PAGO, pago.medio, pago.monto,
                     pago_id=pago.id, credito_id=pago.credito_id,
                     glosa=f"{pago.comprobante} · {pago.credito.cliente.nombre_completo}")  # fmt: skip
    pago.caja_sesion_id = mov.sesion_id


def revertir_cobro(db: Session, pago: Pago) -> None:
    original = db.scalar(
        select(CajaMovimiento).where(
            CajaMovimiento.pago_id == pago.id, CajaMovimiento.concepto == ConceptoMovimiento.PAGO
        )
    )
    sesion = None
    if original is not None and original.sesion_id is not None:
        s = db.get(CajaSesion, original.sesion_id)
        sesion = s if s and s.estado == EstadoSesion.ABIERTA else None
    if original is not None and original.sesion_id is None:
        db.delete(original)  # aún no entró a ninguna caja: simplemente desaparece
        return
    movimiento(db, pago.cobrador_id, TipoMovimiento.EGRESO, ConceptoMovimiento.ANULACION, pago.medio, pago.monto,
               sesion=sesion, usar_sesion_abierta=False, pago_id=pago.id, credito_id=pago.credito_id,
               glosa=f"Anulación {pago.comprobante}")  # fmt: skip


# ----------------------------------------------------------------- operaciones de caja
def abrir(db: Session, user: Usuario, monto_inicial: Decimal) -> CajaSesion:
    if sesion_abierta(db, user.id, lock=True):
        raise _err("Ya tiene una caja abierta")
    caja = _caja_de(db, user)
    sesion = CajaSesion(caja_id=caja.id, usuario_id=user.id, fecha=today(), monto_inicial=monto_inicial)
    db.add(sesion)
    db.flush()
    # Adopta movimientos pendientes (cobros offline, desembolsos sin caja, reversos).
    db.execute(
        update(CajaMovimiento)
        .where(CajaMovimiento.usuario_id == user.id, CajaMovimiento.sesion_id.is_(None))
        .values(sesion_id=sesion.id)
    )
    adoptados = select(CajaMovimiento.pago_id).where(
        CajaMovimiento.sesion_id == sesion.id, CajaMovimiento.concepto == ConceptoMovimiento.PAGO
    )
    db.execute(
        update(Pago)
        .where(Pago.id.in_(adoptados), Pago.caja_sesion_id.is_(None))
        .values(caja_sesion_id=sesion.id)
        .execution_options(synchronize_session=False)
    )
    return sesion


def pendientes(db: Session, usuario_id: int) -> tuple[int, Decimal]:
    neto = case(
        (CajaMovimiento.tipo == TipoMovimiento.INGRESO, CajaMovimiento.monto), else_=-CajaMovimiento.monto
    )
    row = db.execute(
        select(func.count(), func.coalesce(func.sum(neto), 0)).where(
            CajaMovimiento.usuario_id == usuario_id, CajaMovimiento.sesion_id.is_(None)
        )
    ).one()
    return int(row[0]), Decimal(str(row[1]))


def resumen(db: Session, sesion: CajaSesion) -> dict:
    """Esperado del sistema por medio de pago y totales por concepto."""
    filas = db.execute(
        select(
            CajaMovimiento.tipo, CajaMovimiento.concepto, CajaMovimiento.medio, func.sum(CajaMovimiento.monto)
        )
        .where(CajaMovimiento.sesion_id == sesion.id)
        .group_by(CajaMovimiento.tipo, CajaMovimiento.concepto, CajaMovimiento.medio)
    ).all()
    esperado = {m.value: ZERO for m in MedioPago}
    esperado[MedioPago.EFECTIVO.value] = sesion.monto_inicial
    conceptos: dict[str, Decimal] = {}
    ingresos = egresos = ZERO
    for tipo, concepto, medio, total in filas:
        total = Decimal(str(total))
        signo = 1 if tipo == TipoMovimiento.INGRESO else -1
        esperado[medio.value] += signo * total
        key = f"{tipo.value}_{concepto.value}"
        conceptos[key] = conceptos.get(key, ZERO) + total
        if signo > 0:
            ingresos += total
        else:
            egresos += total
    return {
        "esperado": esperado,
        "esperado_digital": sum((esperado[m.value] for m in DIGITALES), ZERO),
        "ingresos": ingresos,
        "egresos": egresos,
        "por_concepto": conceptos,
    }


def gasto_o_ajuste(
    db: Session, user: Usuario, *, tipo: TipoMovimiento, concepto: ConceptoMovimiento, medio: MedioPago,
    monto: Decimal, categoria_id: int | None, glosa: str,
) -> CajaMovimiento:  # fmt: skip
    sesion = sesion_abierta(db, user.id, lock=True)
    if sesion is None:
        raise _err("Abra su caja antes de registrar movimientos")
    if tipo == TipoMovimiento.EGRESO and medio == MedioPago.EFECTIVO:
        disponible = resumen(db, sesion)["esperado"][MedioPago.EFECTIVO.value]
        if monto > disponible:
            raise _err(f"Efectivo insuficiente en caja (disponible S/ {disponible})")
    return movimiento(
        db, user.id, tipo, concepto, medio, monto, sesion=sesion, categoria_id=categoria_id, glosa=glosa
    )


def transferir(db: Session, user: Usuario, destino_id: int, monto: Decimal, glosa: str) -> None:
    origen = sesion_abierta(db, user.id, lock=True)
    if origen is None:
        raise _err("Abra su caja antes de transferir")
    destino = db.scalar(select(CajaSesion).where(CajaSesion.id == destino_id).with_for_update(of=CajaSesion))
    if destino is None or destino.estado != EstadoSesion.ABIERTA:
        raise _err("La caja de destino no está abierta")
    if destino.id == origen.id:
        raise _err("No puede transferir a su misma caja")
    disponible = resumen(db, origen)["esperado"][MedioPago.EFECTIVO.value]
    if monto > disponible:
        raise _err(f"Efectivo insuficiente en caja (disponible S/ {disponible})")
    movimiento(db, user.id, TipoMovimiento.EGRESO, ConceptoMovimiento.TRANSFERENCIA, MedioPago.EFECTIVO, monto,
               sesion=origen, sesion_contraparte_id=destino.id,
               glosa=f"A {destino.caja.nombre}" + (f": {glosa}" if glosa else ""))  # fmt: skip
    movimiento(db, destino.usuario_id, TipoMovimiento.INGRESO, ConceptoMovimiento.TRANSFERENCIA, MedioPago.EFECTIVO,
               monto, sesion=destino, sesion_contraparte_id=origen.id,
               glosa=f"De {origen.caja.nombre}" + (f": {glosa}" if glosa else ""))  # fmt: skip


def cerrar(
    db: Session, sesion: CajaSesion, user: Usuario, conteo: dict[Decimal, int], yape: Decimal, plin: Decimal,
    transferencia: Decimal, observacion: str | None,
) -> CajaSesion:  # fmt: skip
    if sesion.estado != EstadoSesion.ABIERTA:
        raise _err("La caja ya está cerrada")
    validas = {d.valor for d in db.scalars(select(Denominacion).where(Denominacion.activo.is_(True)))}
    invalidas = [str(v) for v in conteo if v not in validas]
    if invalidas:
        raise _err(f"Denominaciones no válidas: {', '.join(invalidas)}", status.HTTP_422_UNPROCESSABLE_ENTITY)
    efectivo = ZERO
    for valor, cant in sorted(conteo.items(), reverse=True):
        if cant <= 0:
            continue
        sub = (valor * cant).quantize(Decimal("0.01"))
        sesion.arqueo.append(ArqueoDetalle(denominacion=valor, cantidad=cant, subtotal=sub))
        efectivo += sub
    r = resumen(db, sesion)
    esp = r["esperado"]
    sesion.esperado_efectivo = esp["EFECTIVO"]
    sesion.esperado_yape = esp["YAPE"]
    sesion.esperado_plin = esp["PLIN"]
    sesion.esperado_transferencia = esp["TRANSFERENCIA"]
    sesion.contado_efectivo = efectivo
    sesion.contado_yape = yape
    sesion.contado_plin = plin
    sesion.contado_transferencia = transferencia
    contado = efectivo + yape + plin + transferencia
    sesion.diferencia = contado - (esp["EFECTIVO"] + esp["YAPE"] + esp["PLIN"] + esp["TRANSFERENCIA"])
    if sesion.diferencia != 0 and len((observacion or "").strip()) < 5:
        raise _err("Explique el faltante o sobrante en la observación", status.HTTP_422_UNPROCESSABLE_ENTITY)
    sesion.observacion = observacion
    sesion.estado = EstadoSesion.CERRADA
    sesion.cierre_at = datetime.now(UTC)
    sesion.cerrado_por = user.id
    return sesion
