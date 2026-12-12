"""Casos de uso de créditos: simular, crear (con renovación), liquidar, castigar y estados."""

from datetime import UTC, date, datetime
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import today
from app.domain import finance as fin
from app.domain.rating import calificar
from app.models import (
    Cliente,
    Credito,
    Cuota,
    EstadoCuota,
    Kardex,
    Parametro,
    PlanCredito,
    Rol,
    TipoKardex,
    Usuario,
)
from app.schemas.credito import CreditoCreate, SimulacionIn, SimulacionOut
from app.services.config_loader import ConfigFinanciera, load_config

ACTIVOS = (fin.EstadoCredito.VIGENTE, fin.EstadoCredito.EN_MORA, fin.EstadoCredito.VENCIDO)


def _http(e: fin.FinanceError) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e))


# ----------------------------------------------------------------- dominio <-> ORM
def to_estado(cuotas: list[Cuota]) -> list[fin.CuotaEstado]:
    return [
        fin.CuotaEstado(
            id=c.id,
            numero=c.numero,
            fecha=c.fecha_vencimiento,
            capital=c.capital,
            interes=c.interes,
            capital_pagado=c.capital_pagado,
            interes_pagado=c.interes_pagado,
            mora_pagada=c.mora_pagada,
            mora_condonada=c.mora_condonada,
            interes_descontado=c.interes_descontado,
            fecha_pago=c.fecha_pago,
        )
        for c in cuotas
    ]


def volcar_estado(cuotas: list[Cuota], estados: list[fin.CuotaEstado]) -> None:
    """Copia el resultado del dominio a las filas ORM."""
    by_id = {e.id: e for e in estados}
    for c in cuotas:
        e = by_id[c.id]
        c.capital_pagado = e.capital_pagado
        c.interes_pagado = e.interes_pagado
        c.mora_pagada = e.mora_pagada
        c.mora_condonada = e.mora_condonada
        c.interes_descontado = e.interes_descontado
        c.fecha_pago = e.fecha_pago if e.pagada else None
        if e.pagada:
            c.estado = EstadoCuota.PAGADA
        elif e.capital_pagado + e.interes_pagado > 0:
            c.estado = EstadoCuota.PARCIAL
        else:
            c.estado = EstadoCuota.PENDIENTE


def refrescar_estado(credito: Credito, corte: date | None = None) -> None:
    """Recalcula estado y días de atraso (no toca estados terminales)."""
    if credito.estado not in ACTIVOS:
        return
    corte = corte or today()
    est = to_estado(credito.cuotas)
    credito.estado = fin.estado_credito(est, corte)
    credito.dias_atraso = fin.dias_atraso_credito(est, corte)
    if credito.estado == fin.EstadoCredito.CANCELADO and credito.cerrado_at is None:
        credito.cerrado_at = datetime.now(UTC)


def mora_pendiente(credito: Credito, cfg: ConfigFinanciera, corte: date | None = None) -> Decimal:
    corte = corte or today()
    return sum((e.mora_pend(corte, cfg.tramos, cfg.gracia) for e in to_estado(credito.cuotas)), Decimal("0"))


# ----------------------------------------------------------------- simulación
def _tasa(db: Session, data: SimulacionIn, user: Usuario | None) -> Decimal:
    if data.tasa_total is not None:
        if user is None or user.rol != Rol.ADMIN:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Solo el administrador puede usar otra tasa")
        return data.tasa_total
    plan = db.scalar(
        select(PlanCredito).where(
            PlanCredito.frecuencia == data.frecuencia,
            PlanCredito.n_cuotas == data.n_cuotas,
            PlanCredito.activo.is_(True),
        )
    )
    if plan is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"No hay un plazo activo de {data.n_cuotas} cuotas con frecuencia {data.frecuencia.value}",
        )
    return plan.tasa_total


def simular(db: Session, data: SimulacionIn, user: Usuario | None) -> tuple[SimulacionOut, fin.PlanCredito]:
    cfg = load_config(db)
    tasa = _tasa(db, data, user)
    desembolso = data.fecha_desembolso or today()
    if data.fecha_primera_cuota and data.fecha_primera_cuota <= desembolso:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "La primera cuota debe ser posterior al desembolso"
        )
    try:
        plan = fin.generar_plan(
            data.monto, tasa, data.n_cuotas, desembolso, fin.Frecuencia(data.frecuencia.value),
            cfg.feriados, data.fecha_primera_cuota, cfg.paso, cfg.modo,
        )  # fmt: skip
        tasas = fin.calcular_tasas(plan.capital, desembolso, plan.cuotas)
    except fin.FinanceError as e:
        raise _http(e) from None
    saldo = plan.total_pagar
    filas = []
    for c in plan.cuotas:
        saldo -= c.monto
        filas.append(
            {
                "numero": c.numero,
                "fecha": c.fecha,
                "capital": c.capital,
                "interes": c.interes,
                "cuota": c.monto,
                "saldo": saldo,
            }  # fmt: skip
        )
    out = SimulacionOut(
        monto=plan.capital,
        n_cuotas=plan.n_cuotas,
        frecuencia=data.frecuencia,
        tasa_total=tasa,
        interes_total=plan.interes_total,
        total_pagar=plan.total_pagar,
        cuota=plan.cuota,
        capital_cuota=plan.capital_cuota,
        interes_cuota=plan.interes_cuota,
        ultima_cuota=plan.cuotas[-1].monto,
        fecha_desembolso=desembolso,
        fecha_primera_cuota=plan.cuotas[0].fecha,
        fecha_fin=plan.fecha_fin,
        tem=tasas.tem,
        tea=tasas.tea,
        tcea=tasas.tcea,
        tope_tea=cfg.tope_tea,
        supera_tope_tea=tasas.tea > cfg.tope_tea,
        cronograma=filas,
    )
    return out, plan


# ----------------------------------------------------------------- creación
def _saldo_kardex(db: Session, credito_id: int) -> Decimal:
    last = db.scalar(
        select(Kardex).where(Kardex.credito_id == credito_id).order_by(Kardex.id.desc()).limit(1)
    )
    return last.saldo if last else Decimal("0")


def registrar_kardex(
    db: Session, credito: Credito, tipo: TipoKardex, *, cargo: Decimal = Decimal("0"),
    abono: Decimal = Decimal("0"), glosa: str = "", usuario: Usuario | None = None, pago_id: int | None = None,
) -> Kardex:  # fmt: skip
    k = Kardex(
        credito_id=credito.id,
        tipo=tipo,
        cargo=cargo,
        abono=abono,
        saldo=_saldo_kardex(db, credito.id) + cargo - abono,
        glosa=glosa,
        usuario_id=usuario.id if usuario else None,
        pago_id=pago_id,
    )
    db.add(k)
    db.flush()
    return k


def crear_credito(db: Session, data: CreditoCreate, user: Usuario) -> Credito:
    cliente = db.get(Cliente, data.cliente_id)
    if cliente is None or not cliente.activo:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cliente no encontrado")
    if cliente.lista_negra:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Cliente en lista negra: {cliente.motivo_lista_negra}")
    cobrador_id = data.cobrador_id or cliente.cobrador_id
    if cobrador_id:
        cob = db.get(Usuario, cobrador_id)
        if cob is None or cob.rol != Rol.COBRADOR:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "El cobrador no existe")

    sim, plan = simular(db, data, user)
    cfg = load_config(db)
    desembolso = sim.fecha_desembolso

    # Renovación: el nuevo crédito cancela el saldo del anterior.
    origen: Credito | None = None
    saldo_ref = Decimal("0")
    if data.credito_origen_id:
        origen = db.scalar(
            select(Credito).where(Credito.id == data.credito_origen_id).with_for_update(of=Credito)
        )
        if origen is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Crédito a renovar no encontrado")
        if origen.cliente_id != cliente.id:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY, "El crédito a renovar es de otro cliente"
            )
        if origen.estado not in ACTIVOS:
            raise HTTPException(status.HTTP_409_CONFLICT, "El crédito a renovar no está activo")
        liq = fin.liquidacion_anticipada(
            to_estado(origen.cuotas), desembolso, cfg.tramos, cfg.anticipado_descuento,
            cfg.anticipado_habilitado, cfg.gracia,
        )  # fmt: skip
        saldo_ref = liq.total
    try:
        ren = fin.calcular_renovacion(plan.capital, saldo_ref)
    except fin.FinanceError as e:
        raise _http(e) from None

    credito = Credito(
        cliente_id=cliente.id,
        cobrador_id=cobrador_id,
        frecuencia=data.frecuencia,
        n_cuotas=plan.n_cuotas,
        capital=plan.capital,
        tasa_total=sim.tasa_total,
        interes_total=plan.interes_total,
        total_pagar=plan.total_pagar,
        cuota=plan.cuota,
        fecha_desembolso=desembolso,
        fecha_primera_cuota=plan.cuotas[0].fecha,
        fecha_fin=plan.fecha_fin,
        tem=sim.tem,
        tea=sim.tea,
        tcea=sim.tcea,
        estado=fin.EstadoCredito.VIGENTE,
        credito_origen_id=origen.id if origen else None,
        saldo_refinanciado=ren.saldo_cancelado,
        monto_entregado=ren.monto_entregado,
        medio_desembolso=data.medio_desembolso,
        num_operacion_desembolso=data.num_operacion_desembolso,
        observaciones=data.observaciones,
        creado_por=user.id,
        cuotas=[
            Cuota(numero=c.numero, fecha_vencimiento=c.fecha, capital=c.capital, interes=c.interes)
            for c in plan.cuotas
        ],
    )
    db.add(credito)
    db.flush()
    credito.codigo = f"CR{desembolso:%y}-{credito.id:06d}"
    registrar_kardex(
        db, credito, TipoKardex.DESEMBOLSO, cargo=credito.total_pagar, usuario=user,
        glosa=f"Desembolso S/ {credito.capital} + interés S/ {credito.interes_total}"
        + (f" (entregado S/ {ren.monto_entregado}, cancela {origen.codigo})" if origen else ""),
    )  # fmt: skip

    from app.services import caja as caja_svc

    caja_svc.registrar_desembolso(db, credito, user)

    if origen is not None:
        est = to_estado(origen.cuotas)
        res = fin.aplicar_cancelacion_total(
            est, desembolso, cfg.tramos, cfg.anticipado_descuento, cfg.anticipado_habilitado, cfg.gracia
        )
        volcar_estado(origen.cuotas, est)
        if res.descuento > 0:
            registrar_kardex(db, origen, TipoKardex.DESCUENTO, abono=res.descuento, usuario=user,
                             glosa="Descuento de interés no devengado por renovación")  # fmt: skip
        registrar_kardex(
            db, origen, TipoKardex.REFINANCIACION, abono=res.capital + res.interes, usuario=user,
            glosa=f"Cancelado con el crédito {credito.codigo} (mora cobrada S/ {res.mora})",
        )  # fmt: skip
        origen.estado = fin.EstadoCredito.REFINANCIADO
        origen.dias_atraso = 0
        origen.cerrado_at = datetime.now(UTC)
    return credito


# ----------------------------------------------------------------- estados diarios
def actualizar_estados(db: Session, corte: date | None = None) -> int:
    """Recalcula estado/días de atraso de créditos activos y la calificación SBS de clientes."""
    corte = corte or today()
    cfg = load_config(db)
    creditos = list(db.scalars(select(Credito).where(Credito.estado.in_(ACTIVOS))))
    peor: dict[int, int] = {}
    for c in creditos:
        refrescar_estado(c, corte)
        peor[c.cliente_id] = max(peor.get(c.cliente_id, 0), c.dias_atraso)
    for cliente in db.scalars(select(Cliente).where(Cliente.id.in_(peor))):
        cliente.calificacion = calificar(peor[cliente.id], cfg.sbs_rangos)
    return len(creditos)


def asegurar_estados_hoy(db: Session) -> None:
    """Ejecuta actualizar_estados una vez al día (primer request del día), sin carreras."""
    hoy = today()
    marca = db.get(Parametro, "_estados_actualizados_al")
    if marca is not None and marca.valor == hoy.isoformat():
        return
    marca = db.scalar(
        select(Parametro)
        .where(Parametro.clave == "_estados_actualizados_al")
        .with_for_update(skip_locked=True)
    )
    if marca is None:
        if db.get(Parametro, "_estados_actualizados_al") is not None:
            return  # otro proceso la está actualizando
        marca = Parametro(clave="_estados_actualizados_al", valor="", descripcion="Uso interno")
        db.add(marca)
    if marca.valor == hoy.isoformat():
        return
    actualizar_estados(db, hoy)
    from app.services.ruta import marcar_promesas_vencidas

    marcar_promesas_vencidas(db, hoy)
    marca.valor = hoy.isoformat()
    db.commit()
