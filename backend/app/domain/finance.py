"""Lógica financiera pura de CrediDiario (sin base de datos ni frameworks).

Replica el Excel de la empresa:
* Interés flat: interes = capital × tasa_total, con tasa_total = tasa_base × n / cuotas_base.
* Capital e interés por cuota se redondean POR SEPARADO al paso (0.10) hacia arriba;
  la última cuota ajusta la diferencia (3000 / 26 → 115.40 + 11.60 = 127; última 125).
* Cronograma diario de lunes a sábado sin feriados; semanal y quincenal.
* Mora fija por día de atraso y por cuota vencida, con tramos.
* Pagos: mora → interés de la cuota más antigua → capital → siguientes cuotas.
* TEM / TEA / TCEA por TIR del flujo real (año de 360 días, convención SBS).

Todo con Decimal; nunca float para dinero.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from enum import StrEnum

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


class Frecuencia(StrEnum):
    DIARIO = "DIARIO"
    SEMANAL = "SEMANAL"
    QUINCENAL = "QUINCENAL"


class RoundMode(StrEnum):
    CEIL = "CEIL"
    HALF_UP = "HALF_UP"


class FinanceError(ValueError):
    """Error de negocio (monto inválido, pago excedido, etc.)."""


def D(v: object) -> Decimal:
    return v if isinstance(v, Decimal) else Decimal(str(v))


def money(v: Decimal) -> Decimal:
    return v.quantize(CENT, rounding=ROUND_HALF_UP)


def round_step(value: Decimal, step: Decimal = Decimal("0.10"), mode: RoundMode = RoundMode.CEIL) -> Decimal:
    """Redondea al múltiplo de `step` (CEIL = hacia arriba, como el Excel)."""
    step = D(step)
    if step <= 0:
        return money(value)
    units = (D(value) / step).quantize(
        Decimal("1"), rounding=ROUND_CEILING if mode == RoundMode.CEIL else ROUND_HALF_UP
    )
    return money(units * step)


def tasa_por_plazo(n_cuotas: int, tasa_base: Decimal = Decimal("0.10"), cuotas_base: int = 26) -> Decimal:
    """Interés total del crédito: 10 % cada 26 cuotas → 52 cuotas = 20 %."""
    return (D(tasa_base) * n_cuotas / cuotas_base).quantize(Decimal("0.000001"))


# --------------------------------------------------------------------------- cuotas
@dataclass(frozen=True)
class CuotaPlan:
    numero: int
    fecha: date
    capital: Decimal
    interes: Decimal

    @property
    def monto(self) -> Decimal:
        return self.capital + self.interes


@dataclass(frozen=True)
class PlanCredito:
    capital: Decimal
    tasa_total: Decimal
    n_cuotas: int
    interes_total: Decimal
    total_pagar: Decimal
    cuota: Decimal
    capital_cuota: Decimal
    interes_cuota: Decimal
    cuotas: list[CuotaPlan]

    @property
    def fecha_fin(self) -> date:
        return self.cuotas[-1].fecha


def calcular_cuotas(
    capital: Decimal,
    tasa_total: Decimal,
    n_cuotas: int,
    step: Decimal = Decimal("0.10"),
    mode: RoundMode = RoundMode.CEIL,
) -> tuple[Decimal, list[tuple[Decimal, Decimal]]]:
    """Devuelve (interes_total, [(capital_i, interes_i)]) con la última cuota ajustada."""
    capital = money(D(capital))
    if capital <= 0:
        raise FinanceError("El monto debe ser mayor que cero")
    if n_cuotas < 1:
        raise FinanceError("El número de cuotas debe ser al menos 1")
    interes_total = money(capital * D(tasa_total))
    cap_c = round_step(capital / n_cuotas, step, mode)
    int_c = round_step(interes_total / n_cuotas, step, mode)
    filas: list[tuple[Decimal, Decimal]] = []
    cap_rest, int_rest = capital, interes_total
    for i in range(1, n_cuotas + 1):
        if i == n_cuotas:
            c, it = cap_rest, int_rest
        else:
            c, it = min(cap_c, cap_rest), min(int_c, int_rest)
        filas.append((c, it))
        cap_rest -= c
        int_rest -= it
    return interes_total, filas


def es_habil(d: date, feriados: set[date]) -> bool:
    return d.weekday() != 6 and d not in feriados  # 6 = domingo


def siguiente_habil(d: date, feriados: set[date]) -> date:
    while not es_habil(d, feriados):
        d += timedelta(days=1)
    return d


def generar_fechas(
    fecha_desembolso: date,
    n_cuotas: int,
    frecuencia: Frecuencia = Frecuencia.DIARIO,
    feriados: Iterable[date] = (),
    primera_cuota: date | None = None,
) -> list[date]:
    """Fechas de vencimiento.

    DIARIO: días hábiles consecutivos (lunes a sábado, sin feriados) desde el día siguiente.
    SEMANAL / QUINCENAL: cada 7 / 14 días desde la primera cuota; si cae en domingo o
    feriado se cobra el siguiente día hábil sin desplazar el resto del calendario.
    """
    fer = set(feriados)
    fechas: list[date] = []
    if frecuencia == Frecuencia.DIARIO:
        d = siguiente_habil(primera_cuota or fecha_desembolso + timedelta(days=1), fer)
        while len(fechas) < n_cuotas:
            fechas.append(d)
            d = siguiente_habil(d + timedelta(days=1), fer)
        return fechas
    paso = 7 if frecuencia == Frecuencia.SEMANAL else 14
    base = primera_cuota or fecha_desembolso + timedelta(days=paso)
    for i in range(n_cuotas):
        fechas.append(siguiente_habil(base + timedelta(days=paso * i), fer))
    return fechas


def generar_plan(
    capital: Decimal,
    tasa_total: Decimal,
    n_cuotas: int,
    fecha_desembolso: date,
    frecuencia: Frecuencia = Frecuencia.DIARIO,
    feriados: Iterable[date] = (),
    primera_cuota: date | None = None,
    step: Decimal = Decimal("0.10"),
    mode: RoundMode = RoundMode.CEIL,
) -> PlanCredito:
    interes_total, filas = calcular_cuotas(capital, tasa_total, n_cuotas, step, mode)
    fechas = generar_fechas(fecha_desembolso, n_cuotas, frecuencia, feriados, primera_cuota)
    cuotas = [CuotaPlan(i + 1, f, c, it) for i, (f, (c, it)) in enumerate(zip(fechas, filas, strict=True))]
    capital = money(D(capital))
    return PlanCredito(
        capital=capital,
        tasa_total=D(tasa_total),
        n_cuotas=n_cuotas,
        interes_total=interes_total,
        total_pagar=capital + interes_total,
        cuota=cuotas[0].monto,
        capital_cuota=cuotas[0].capital,
        interes_cuota=cuotas[0].interes,
        cuotas=cuotas,
    )


# --------------------------------------------------------------------------- TIR
def _xnpv(rate: float, flujos: Sequence[tuple[date, float]]) -> float:
    t0 = flujos[0][0]
    return sum(cf / (1 + rate) ** ((d - t0).days / 360) for d, cf in flujos)


def tasa_efectiva_anual(flujos: Sequence[tuple[date, Decimal]]) -> Decimal:
    """TEA por TIR con fechas reales (año de 360 días). Bisección robusta en (−0.99, 1e6)."""
    f = [(d, float(cf)) for d, cf in flujos]
    if not any(cf < 0 for _, cf in f) or not any(cf > 0 for _, cf in f):
        raise FinanceError("El flujo debe tener desembolso y pagos")
    lo, hi = -0.99, 1.0
    while _xnpv(hi, f) > 0 and hi < 1e7:
        hi *= 4
    for _ in range(300):
        mid = (lo + hi) / 2
        if _xnpv(mid, f) > 0:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-12:
            break
    return Decimal(str((lo + hi) / 2)).quantize(Decimal("0.000001"))


@dataclass(frozen=True)
class Tasas:
    tem: Decimal
    tea: Decimal
    tcea: Decimal


def calcular_tasas(
    capital: Decimal,
    fecha_desembolso: date,
    cuotas: Sequence[CuotaPlan],
    costos_iniciales: Decimal = ZERO,
    costos_por_cuota: Decimal = ZERO,
) -> Tasas:
    """TEA: flujo capital vs cuotas. TCEA: incluye todos los costos (comisiones, seguros).

    TEM equivalente = (1 + TEA)^(30/360) − 1.
    """
    base = [(fecha_desembolso, -D(capital))] + [(c.fecha, c.monto) for c in cuotas]
    tea = tasa_efectiva_anual(base)
    total = [(fecha_desembolso, -(D(capital) - D(costos_iniciales)))] + [
        (c.fecha, c.monto + D(costos_por_cuota)) for c in cuotas
    ]
    tcea = tasa_efectiva_anual(total)
    tem = Decimal(str(math.pow(1 + float(tea), 30 / 360) - 1)).quantize(Decimal("0.000001"))
    return Tasas(tem=tem, tea=tea, tcea=tcea)


# --------------------------------------------------------------------------- mora
@dataclass(frozen=True)
class TramoMora:
    dias_desde: int
    dias_hasta: int | None
    monto_dia: Decimal


DEFAULT_TRAMOS = (TramoMora(1, None, Decimal("0.50")),)


@dataclass(frozen=True)
class PoliticaMora:
    """Regla de mora de la empresa.

    Los topes son opcionales (None = sin tope) y limitan la mora GENERADA:
    - `tope_cuota`: máximo de mora que puede acumular una cuota.
    - `tope_credito`: máximo de mora de todo el crédito. Se reparte de la cuota más antigua a
      la más nueva, y la mora ya pagada o condonada consume tope, así el total cobrado nunca
      lo supera aunque el tope se active con el crédito en curso.
    """

    tramos: tuple[TramoMora, ...] = DEFAULT_TRAMOS
    gracia: int = 0
    tope_cuota: Decimal | None = None
    tope_credito: Decimal | None = None


DEFAULT_POLITICA = PoliticaMora()


def mora_por_dias(dias: int, tramos: Sequence[TramoMora] = DEFAULT_TRAMOS, gracia: int = 0) -> Decimal:
    """Mora acumulada de UNA cuota con `dias` de atraso: suma el monto del tramo de cada día."""
    total = ZERO
    for dia in range(gracia + 1, dias + 1):
        for t in tramos:
            if dia >= t.dias_desde and (t.dias_hasta is None or dia <= t.dias_hasta):
                total += D(t.monto_dia)
                break
    return money(total)


# --------------------------------------------------------------------------- estado de cuotas
@dataclass
class CuotaEstado:
    """Estado mutable de una cuota para aplicar pagos."""

    id: int
    numero: int
    fecha: date
    capital: Decimal
    interes: Decimal
    capital_pagado: Decimal = ZERO
    interes_pagado: Decimal = ZERO
    mora_pagada: Decimal = ZERO
    mora_condonada: Decimal = ZERO
    interes_descontado: Decimal = ZERO  # interés no devengado perdonado por pago anticipado
    fecha_pago: date | None = None  # fecha en que se completó capital + interés

    @property
    def capital_pend(self) -> Decimal:
        return self.capital - self.capital_pagado

    @property
    def interes_pend(self) -> Decimal:
        return self.interes - self.interes_pagado - self.interes_descontado

    @property
    def saldo(self) -> Decimal:
        return self.capital_pend + self.interes_pend

    @property
    def pagada(self) -> bool:
        return self.saldo <= 0

    def dias_atraso(self, corte: date) -> int:
        fin = self.fecha_pago if self.pagada and self.fecha_pago else corte
        return max(0, (fin - self.fecha).days)

    def mora_generada(self, corte: date, pol: PoliticaMora = DEFAULT_POLITICA) -> Decimal:
        """Mora de esta cuota sola (con el tope por cuota, sin el tope del crédito)."""
        m = mora_por_dias(self.dias_atraso(corte), pol.tramos, pol.gracia)
        return min(m, money(pol.tope_cuota)) if pol.tope_cuota is not None else m

    @property
    def mora_aplicada(self) -> Decimal:
        return self.mora_pagada + self.mora_condonada


def moras_pendientes(
    cuotas: Sequence[CuotaEstado], corte: date, pol: PoliticaMora = DEFAULT_POLITICA
) -> dict[int, Decimal]:
    """Mora pendiente por cuota (id → monto) aplicando ambos topes."""
    res: dict[int, Decimal] = {}
    disponible = money(pol.tope_credito) if pol.tope_credito is not None else None
    for c in sorted(cuotas, key=lambda c: c.numero):
        gen = c.mora_generada(corte, pol)
        if disponible is not None:
            gen = min(gen, disponible)
            disponible = max(ZERO, disponible - max(gen, c.mora_aplicada))
        res[c.id] = max(ZERO, gen - c.mora_aplicada)
    return res


def mora_pendiente(
    cuotas: Sequence[CuotaEstado], corte: date, pol: PoliticaMora = DEFAULT_POLITICA
) -> Decimal:
    return sum(moras_pendientes(cuotas, corte, pol).values(), ZERO)


@dataclass
class Aplicacion:
    cuota_id: int
    numero: int
    mora: Decimal = ZERO
    interes: Decimal = ZERO
    capital: Decimal = ZERO

    @property
    def total(self) -> Decimal:
        return self.mora + self.interes + self.capital


@dataclass
class ResultadoPago:
    monto: Decimal
    mora: Decimal
    interes: Decimal
    capital: Decimal
    descuento: Decimal
    detalle: list[Aplicacion] = field(default_factory=list)

    @property
    def cuotas_completadas(self) -> list[int]:
        return [a.numero for a in self.detalle if a.capital + a.interes > 0]


def deuda_total(cuotas: Sequence[CuotaEstado], corte: date, pol: PoliticaMora = DEFAULT_POLITICA) -> Decimal:
    return sum((c.saldo for c in cuotas), ZERO) + mora_pendiente(cuotas, corte, pol)


def aplicar_pago(
    cuotas: Sequence[CuotaEstado],
    monto: Decimal,
    corte: date,
    pol: PoliticaMora = DEFAULT_POLITICA,
) -> ResultadoPago:
    """Aplica un pago (muta `cuotas`). Orden: toda la mora pendiente (de la cuota más antigua
    a la más nueva) → interés de la cuota más antigua → su capital → siguientes cuotas.
    """
    monto = money(D(monto))
    if monto <= 0:
        raise FinanceError("El monto del pago debe ser mayor que cero")
    deuda = deuda_total(cuotas, corte, pol)
    if monto > deuda:
        raise FinanceError(f"El pago (S/ {monto}) excede la deuda total (S/ {deuda})")

    ordenadas = sorted(cuotas, key=lambda c: c.numero)
    apl: dict[int, Aplicacion] = {}

    def a(c: CuotaEstado) -> Aplicacion:
        return apl.setdefault(c.id, Aplicacion(c.id, c.numero))

    resto = monto
    # 1) mora
    pend = moras_pendientes(cuotas, corte, pol)
    for c in ordenadas:
        if resto <= 0:
            break
        m = min(resto, pend[c.id])
        if m > 0:
            c.mora_pagada += m
            a(c).mora += m
            resto -= m
    # 2) interés y capital, cuota por cuota
    for c in ordenadas:
        if resto <= 0:
            break
        i = min(resto, c.interes_pend)
        if i > 0:
            c.interes_pagado += i
            a(c).interes += i
            resto -= i
        k = min(resto, c.capital_pend)
        if k > 0:
            c.capital_pagado += k
            a(c).capital += k
            resto -= k
        if c.pagada and c.fecha_pago is None:
            c.fecha_pago = corte

    detalle = sorted(apl.values(), key=lambda x: x.numero)
    return ResultadoPago(
        monto=monto,
        mora=sum((x.mora for x in detalle), ZERO),
        interes=sum((x.interes for x in detalle), ZERO),
        capital=sum((x.capital for x in detalle), ZERO),
        descuento=ZERO,
        detalle=detalle,
    )


@dataclass(frozen=True)
class Liquidacion:
    mora: Decimal
    capital: Decimal
    interes: Decimal
    descuento: Decimal  # interés no devengado que se perdona

    @property
    def total(self) -> Decimal:
        return self.mora + self.capital + self.interes - self.descuento


def liquidacion_anticipada(
    cuotas: Sequence[CuotaEstado],
    corte: date,
    pol: PoliticaMora = DEFAULT_POLITICA,
    descuento_pct: Decimal = Decimal("1"),
    habilitado: bool = True,
) -> Liquidacion:
    """Monto para cancelar hoy. Interés no devengado = interés pendiente de cuotas que
    vencen DESPUÉS de la fecha de corte; se descuenta `descuento_pct` de ese interés."""
    no_devengado = sum((c.interes_pend for c in cuotas if c.fecha > corte), ZERO)
    descuento = money(no_devengado * D(descuento_pct)) if habilitado else ZERO
    return Liquidacion(
        mora=mora_pendiente(cuotas, corte, pol),
        capital=sum((c.capital_pend for c in cuotas), ZERO),
        interes=sum((c.interes_pend for c in cuotas), ZERO),
        descuento=descuento,
    )


def aplicar_cancelacion_total(
    cuotas: Sequence[CuotaEstado],
    corte: date,
    pol: PoliticaMora = DEFAULT_POLITICA,
    descuento_pct: Decimal = Decimal("1"),
    habilitado: bool = True,
) -> ResultadoPago:
    """Cancela todo con descuento. El descuento se registra como `interes_descontado` en las
    cuotas futuras (desde la última) y el resto se aplica como un pago normal."""
    liq = liquidacion_anticipada(cuotas, corte, pol, descuento_pct, habilitado)
    por_descontar = liq.descuento
    for c in sorted((c for c in cuotas if c.fecha > corte), key=lambda c: -c.numero):
        if por_descontar <= 0:
            break
        x = min(por_descontar, c.interes_pend)
        c.interes_descontado += x
        por_descontar -= x
    if liq.total > 0:
        res = aplicar_pago(cuotas, liq.total, corte, pol)
    else:
        res = ResultadoPago(ZERO, ZERO, ZERO, ZERO, ZERO)
    for c in cuotas:
        if c.pagada and c.fecha_pago is None:
            c.fecha_pago = corte
    res.descuento = liq.descuento
    return res


# --------------------------------------------------------------------------- estado del crédito
class EstadoCredito(StrEnum):
    VIGENTE = "VIGENTE"
    EN_MORA = "EN_MORA"
    VENCIDO = "VENCIDO"
    CANCELADO = "CANCELADO"
    REFINANCIADO = "REFINANCIADO"
    CASTIGADO = "CASTIGADO"


def dias_atraso_credito(cuotas: Sequence[CuotaEstado], corte: date) -> int:
    """Días de atraso de la cuota impaga más antigua (0 si está al día)."""
    vencidas = [c for c in cuotas if not c.pagada and c.fecha < corte]
    return max(((corte - c.fecha).days for c in vencidas), default=0)


def estado_credito(cuotas: Sequence[CuotaEstado], corte: date) -> EstadoCredito:
    if all(c.pagada for c in cuotas):
        return EstadoCredito.CANCELADO
    fin = max(c.fecha for c in cuotas)
    if corte > fin:
        return EstadoCredito.VENCIDO
    if dias_atraso_credito(cuotas, corte) > 0:
        return EstadoCredito.EN_MORA
    return EstadoCredito.VIGENTE


# --------------------------------------------------------------------------- renovación
@dataclass(frozen=True)
class Renovacion:
    capital_nuevo: Decimal
    saldo_cancelado: Decimal
    monto_entregado: Decimal


def calcular_renovacion(capital_nuevo: Decimal, saldo_anterior: Decimal) -> Renovacion:
    """El nuevo crédito cancela el saldo del anterior; al cliente se le entrega la diferencia."""
    capital_nuevo, saldo_anterior = money(D(capital_nuevo)), money(D(saldo_anterior))
    if saldo_anterior < 0:
        raise FinanceError("Saldo anterior inválido")
    if capital_nuevo < saldo_anterior:
        raise FinanceError(
            f"El nuevo monto (S/ {capital_nuevo}) no cubre el saldo anterior (S/ {saldo_anterior})"
        )
    return Renovacion(capital_nuevo, saldo_anterior, capital_nuevo - saldo_anterior)


# --------------------------------------------------------------------------- migración desde Excel
@dataclass(frozen=True)
class PlanMigrado:
    n_cuotas: int
    pagadas: int  # cuotas ya canceladas antes de migrar
    cuotas: list[tuple[Decimal, Decimal]]  # (capital, interés) de TODAS las cuotas, en orden
    total_pagar: Decimal
    capital: Decimal
    interes_total: Decimal
    ajustado: bool  # el plazo informado no alcanzaba para el saldo y se amplió


def plan_migrado(n_cuotas: int, cuota: Decimal, saldo: Decimal, tasa_total: Decimal) -> PlanMigrado:
    """Reconstruye un crédito del Excel a partir de plazo, cuota y saldo actual.

    Cuotas restantes = ceil(saldo / cuota); la última absorbe la diferencia. Las anteriores se
    consideran pagadas. Capital e interés de cada cuota se separan con la tasa del plazo
    (cuota / (1 + tasa)), porque el Excel no guarda el capital original.
    """
    cuota, saldo = D(cuota), D(saldo)
    if n_cuotas < 1 or cuota <= 0 or saldo <= 0:
        raise FinanceError("Plazo, cuota y saldo deben ser mayores que cero")
    restantes = int((saldo / cuota).to_integral_value(rounding=ROUND_CEILING))
    ajustado = restantes > n_cuotas
    n = max(n_cuotas, restantes)
    pagadas = n - restantes
    montos = [cuota] * (n - 1) + [money(saldo - cuota * (restantes - 1))]
    factor = 1 + D(tasa_total)
    filas: list[tuple[Decimal, Decimal]] = []
    for m in montos:
        cap = money(m / factor)
        filas.append((cap, money(m - cap)))
    capital = sum((c for c, _ in filas), ZERO)
    interes = sum((i for _, i in filas), ZERO)
    return PlanMigrado(n, pagadas, filas, capital + interes, capital, interes, ajustado)


def fechas_hacia_atras(
    desde: date, n: int, frecuencia: Frecuencia, feriados: Iterable[date] = ()
) -> list[date]:
    """`n` fechas de cobro anteriores a `desde`, en orden cronológico (para cuotas ya pagadas)."""
    fer = set(feriados)
    out: list[date] = []
    d = desde
    paso = {Frecuencia.DIARIO: 1, Frecuencia.SEMANAL: 7, Frecuencia.QUINCENAL: 14}[frecuencia]
    while len(out) < n:
        d -= timedelta(days=paso)
        if frecuencia == Frecuencia.DIARIO:
            while not es_habil(d, fer):
                d -= timedelta(days=1)
        out.append(d)
    return list(reversed(out))
