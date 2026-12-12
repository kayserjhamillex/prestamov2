"""Ruta de cobranza del día y registro de visitas (PAGÓ / NO PAGÓ / PARCIAL / promesa)."""

from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Credito, MotivoNoPago, Pago, ResultadoVisita, Usuario, Visita
from app.services import creditos as csvc
from app.services.config_loader import ConfigFinanciera

ZERO = Decimal("0")


def monto_vencido(credito: Credito, corte: date, cfg: ConfigFinanciera) -> tuple[Decimal, Decimal, int]:
    """(saldo de cuotas que vencen hasta `corte`, mora pendiente, n.º de cuotas vencidas o de hoy)."""
    saldo = ZERO
    n = 0
    for q in credito.cuotas:
        if q.fecha_vencimiento <= corte and q.saldo > 0:
            saldo += q.saldo
            n += 1
    mora = csvc.mora_pendiente(credito, cfg, corte)
    return saldo, mora, n


def resolver_promesas(db: Session, credito_id: int, corte: date) -> None:
    """Un pago cumple las promesas vigentes del crédito; las vencidas sin pago quedan incumplidas."""
    db.execute(
        update(Visita)
        .where(
            Visita.credito_id == credito_id,
            Visita.promesa_cumplida.is_(None),
            Visita.fecha_promesa.is_not(None),
            Visita.fecha_promesa >= corte,
        )  # fmt: skip
        .values(promesa_cumplida=True)
    )
    db.execute(
        update(Visita)
        .where(
            Visita.credito_id == credito_id,
            Visita.promesa_cumplida.is_(None),
            Visita.fecha_promesa.is_not(None),
            Visita.fecha_promesa < corte,
        )  # fmt: skip
        .values(promesa_cumplida=False)
    )


def marcar_promesas_vencidas(db: Session, hoy: date) -> None:
    db.execute(
        update(Visita)
        .where(
            Visita.promesa_cumplida.is_(None), Visita.fecha_promesa.is_not(None), Visita.fecha_promesa < hoy
        )
        .values(promesa_cumplida=False)
    )


def visita_por_pago(db: Session, pago: Pago, credito: Credito, esperado: Decimal, user: Usuario) -> Visita:
    v = Visita(
        credito_id=credito.id,
        cobrador_id=user.id,
        fecha=pago.fecha_corte,
        resultado=ResultadoVisita.PAGO if pago.monto >= esperado else ResultadoVisita.PARCIAL,
        pago_id=pago.id,
        monto_esperado=esperado,
        lat=pago.lat,
        lng=pago.lng,
        idempotency_key=f"v-{pago.idempotency_key}"[:64],
    )
    db.add(v)
    return v


def registrar_no_pago(
    db: Session, credito: Credito, user: Usuario, *, fecha: date, motivo: MotivoNoPago,
    fecha_promesa: date | None, monto_promesa: Decimal | None, observacion: str | None,
    lat: Decimal | None, lng: Decimal | None, idempotency_key: str, esperado: Decimal,
) -> tuple[Visita, bool]:  # fmt: skip
    previa = db.scalar(select(Visita).where(Visita.idempotency_key == idempotency_key))
    if previa is not None:
        return previa, False
    if motivo == MotivoNoPago.PROMESA:
        if fecha_promesa is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY, "Indique la fecha de la promesa de pago"
            )
        if fecha_promesa < fecha:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY, "La promesa debe ser de hoy en adelante"
            )
    v = Visita(
        credito_id=credito.id,
        cobrador_id=user.id,
        fecha=fecha,
        resultado=ResultadoVisita.NO_PAGO,
        motivo=motivo,
        fecha_promesa=fecha_promesa if motivo == MotivoNoPago.PROMESA else None,
        monto_promesa=monto_promesa if motivo == MotivoNoPago.PROMESA else None,
        monto_esperado=esperado,
        observacion=observacion,
        lat=lat,
        lng=lng,
        idempotency_key=idempotency_key,
    )
    db.add(v)
    db.flush()
    return v, True
