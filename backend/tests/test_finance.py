from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from app.domain import finance as fin
from app.domain.finance import (
    CuotaEstado,
    EstadoCredito,
    FinanceError,
    Frecuencia,
    RoundMode,
    TramoMora,
    aplicar_cancelacion_total,
    aplicar_pago,
    calcular_cuotas,
    calcular_renovacion,
    calcular_tasas,
    dias_atraso_credito,
    estado_credito,
    generar_fechas,
    generar_plan,
    liquidacion_anticipada,
    mora_por_dias,
    round_step,
    tasa_por_plazo,
)
from app.domain.rating import calificar


# ---------------------------------------------------------------- cuota, interés y redondeo
def test_caso_excel_3000_26_cuotas():
    interes, filas = calcular_cuotas(D("3000"), D("0.10"), 26)
    assert interes == D("300.00")
    assert filas[0] == (D("115.40"), D("11.60"))  # cuota 127
    assert sum(c + i for c, i in filas[:-1]) == D("127") * 25
    assert filas[-1] == (D("115.00"), D("10.00"))  # última cuota ajusta a 125
    assert sum(c for c, _ in filas) == D("3000.00")
    assert sum(c + i for c, i in filas) == D("3300.00")


@pytest.mark.parametrize(
    ("capital", "n", "cuota"),
    [  # cuotas reales de la hoja LIST del Excel
        ("300", 26, "12.80"),
        ("200", 26, "8.50"),
        ("1000", 26, "42.40"),
        ("1000", 39, "29.60"),
        ("1000", 52, "23.20"),
    ],
)
def test_cuotas_coinciden_con_excel(capital, n, cuota):
    _, filas = calcular_cuotas(D(capital), tasa_por_plazo(n), n)
    assert filas[0][0] + filas[0][1] == D(cuota)


def test_tasa_por_plazo():
    assert tasa_por_plazo(26) == D("0.100000")
    assert tasa_por_plazo(39) == D("0.150000")
    assert tasa_por_plazo(52) == D("0.200000")
    assert tasa_por_plazo(104) == D("0.400000")


def test_round_step_modos():
    assert round_step(D("126.92")) == D("127.00")
    assert round_step(D("126.92"), mode=RoundMode.HALF_UP) == D("126.90")
    assert round_step(D("11.538"), D("0.10")) == D("11.60")


def test_monto_invalido():
    with pytest.raises(FinanceError):
        calcular_cuotas(D("0"), D("0.1"), 26)


def test_cuotas_nunca_negativas_con_plazo_largo():
    _, filas = calcular_cuotas(D("100"), tasa_por_plazo(104), 104)
    assert all(c >= 0 and i >= 0 for c, i in filas)
    assert sum(c for c, _ in filas) == D("100.00")


# ---------------------------------------------------------------- fechas
def test_fechas_diarias_saltan_domingo_como_excel():
    # Excel Hoja2: desembolso 30/09/2026, la cuota 4 cae lunes 05/10 (domingo 04/10 saltado)
    fechas = generar_fechas(date(2026, 9, 30), 26, Frecuencia.DIARIO)
    assert fechas[0] == date(2026, 10, 1)
    assert fechas[3] == date(2026, 10, 5)
    assert all(f.weekday() != 6 for f in fechas)
    assert len(set(fechas)) == 26


def test_fechas_diarias_saltan_feriados():
    feriados = {date(2026, 10, 8)}
    fechas = generar_fechas(date(2026, 10, 6), 3, Frecuencia.DIARIO, feriados)
    assert fechas == [date(2026, 10, 7), date(2026, 10, 9), date(2026, 10, 10)]


def test_fechas_semanales_y_feriado():
    fechas = generar_fechas(date(2026, 1, 1), 4, Frecuencia.SEMANAL, primera_cuota=date(2026, 7, 21))
    assert fechas == [date(2026, 7, 21), date(2026, 7, 28), date(2026, 8, 4), date(2026, 8, 11)]
    fechas = generar_fechas(date(2026, 1, 1), 2, Frecuencia.SEMANAL, {date(2026, 7, 28)}, date(2026, 7, 21))
    assert fechas[1] == date(2026, 7, 29)


def test_fechas_quincenales():
    fechas = generar_fechas(date(2026, 3, 2), 2, Frecuencia.QUINCENAL)
    assert fechas == [date(2026, 3, 16), date(2026, 3, 30)]


# ---------------------------------------------------------------- tasas por TIR
def test_tasas_tir_3000_26():
    plan = generar_plan(D("3000"), D("0.10"), 26, date(2026, 9, 30))
    t = calcular_tasas(plan.capital, date(2026, 9, 30), plan.cuotas)
    # 10 % flat en ~30 días con amortización diaria ≈ 20 % efectivo mensual
    assert D("0.18") < t.tem < D("0.24")
    assert t.tea > D("5")  # > 500 % anual
    assert t.tcea == t.tea  # sin costos adicionales
    con_costos = calcular_tasas(plan.capital, date(2026, 9, 30), plan.cuotas, costos_iniciales=D("30"))
    assert con_costos.tcea > con_costos.tea


def test_tir_verifica_vpn_cero():
    # 1000 hoy, 1100 en 360 días → TEA = 10 %
    from app.domain.finance import tasa_efectiva_anual

    tea = tasa_efectiva_anual([(date(2026, 1, 1), D("-1000")), (date(2026, 12, 27), D("1100"))])
    assert abs(tea - D("0.10")) < D("0.0001")


# ---------------------------------------------------------------- mora
def test_mora_por_dias_como_excel():
    # "7/6.5/6" del Excel = 14, 13 y 12 días a S/ 0.50
    assert [mora_por_dias(d) for d in (14, 13, 12)] == [D("7.00"), D("6.50"), D("6.00")]
    assert mora_por_dias(0) == D("0.00")


def test_mora_por_tramos_y_gracia():
    tramos = [TramoMora(1, 30, D("0.50")), TramoMora(31, None, D("1.00"))]
    assert mora_por_dias(32, tramos) == D("17.00")
    assert mora_por_dias(3, gracia=2) == D("0.50")


# ---------------------------------------------------------------- aplicación de pagos
def _estado(plan, desde_id=1):
    return [
        CuotaEstado(desde_id + i, c.numero, c.fecha, c.capital, c.interes) for i, c in enumerate(plan.cuotas)
    ]


@pytest.fixture()
def plan():
    return generar_plan(D("3000"), D("0.10"), 26, date(2026, 9, 30))


def test_pago_exacto_de_una_cuota(plan):
    cuotas = _estado(plan)
    r = aplicar_pago(cuotas, D("127"), plan.cuotas[0].fecha)
    assert (r.mora, r.interes, r.capital) == (D("0"), D("11.60"), D("115.40"))
    assert cuotas[0].pagada and not cuotas[1].pagada


def test_pago_parcial_cubre_interes_primero(plan):
    cuotas = _estado(plan)
    r = aplicar_pago(cuotas, D("50"), plan.cuotas[0].fecha)
    assert r.interes == D("11.60") and r.capital == D("38.40")
    assert cuotas[0].saldo == D("77.00")


def test_pago_con_mora_aplica_mora_primero(plan):
    cuotas = _estado(plan)
    corte = plan.cuotas[2].fecha  # cuota 1 con 2 días, cuota 2 con 1 día de atraso
    d1 = (corte - plan.cuotas[0].fecha).days
    d2 = (corte - plan.cuotas[1].fecha).days
    mora_esperada = mora_por_dias(d1) + mora_por_dias(d2)
    r = aplicar_pago(cuotas, D("127") + mora_esperada, corte)
    assert r.mora == mora_esperada
    assert cuotas[0].pagada and cuotas[1].saldo == D("127")


def test_pago_adelantado_cubre_varias_cuotas(plan):
    cuotas = _estado(plan)
    r = aplicar_pago(cuotas, D("381"), plan.cuotas[0].fecha - timedelta(days=1))
    assert [a.numero for a in r.detalle] == [1, 2, 3]
    assert all(c.pagada for c in cuotas[:3])


def test_pago_excedido_rechazado(plan):
    with pytest.raises(FinanceError):
        aplicar_pago(_estado(plan), D("3300.01"), plan.cuotas[0].fecha)


def test_mora_deja_de_crecer_al_pagar_cuota(plan):
    cuotas = _estado(plan)
    corte = plan.cuotas[0].fecha + timedelta(days=3)
    # la mora de TODAS las cuotas vencidas se cubre antes que capital/interés
    deuda_mora = fin.mora_pendiente(cuotas, corte)
    aplicar_pago(cuotas, D("127") + deuda_mora, corte)
    assert cuotas[0].pagada
    assert fin.moras_pendientes(cuotas, corte + timedelta(days=10))[cuotas[0].id] == 0


def test_cancelacion_anticipada_con_descuento(plan):
    cuotas = _estado(plan)
    corte = plan.cuotas[9].fecha  # 10 cuotas devengadas al día de hoy
    aplicar_pago(cuotas, D("127") * 10, corte)
    liq = liquidacion_anticipada(cuotas, corte, descuento_pct=D("1"))
    assert liq.descuento == D("11.60") * 15 + D("10.00")  # interés de cuotas 11..26
    r = aplicar_cancelacion_total(cuotas, corte, descuento_pct=D("1"))
    assert all(c.pagada for c in cuotas)
    assert r.monto == liq.total
    assert r.descuento == liq.descuento
    sin = liquidacion_anticipada(_estado(plan), corte, habilitado=False)
    assert sin.descuento == 0


# ---------------------------------------------------------------- estado y calificación
def test_estado_credito(plan):
    cuotas = _estado(plan)
    assert estado_credito(cuotas, plan.cuotas[0].fecha) == EstadoCredito.VIGENTE
    assert estado_credito(cuotas, plan.cuotas[1].fecha) == EstadoCredito.EN_MORA
    assert dias_atraso_credito(cuotas, plan.cuotas[0].fecha + timedelta(days=5)) == 5
    assert estado_credito(cuotas, plan.fecha_fin + timedelta(days=1)) == EstadoCredito.VENCIDO
    aplicar_pago(cuotas, D("3300"), plan.cuotas[0].fecha - timedelta(days=1))
    assert estado_credito(cuotas, plan.fecha_fin + timedelta(days=1)) == EstadoCredito.CANCELADO


def test_calificacion_sbs():
    assert [calificar(d) for d in (0, 8, 9, 30, 31, 60, 61, 120, 121)] == [
        "NORMAL", "NORMAL", "CPP", "CPP", "DEFICIENTE", "DEFICIENTE", "DUDOSO", "DUDOSO", "PERDIDA",
    ]  # fmt: skip


# ---------------------------------------------------------------- renovación
def test_renovacion_con_saldo_anterior():
    r = calcular_renovacion(D("3000"), D("800.50"))
    assert r.monto_entregado == D("2199.50")
    with pytest.raises(FinanceError):
        calcular_renovacion(D("500"), D("800"))


# ------------------------------------------------------------------ migración desde el Excel
def test_plan_migrado_fila_real_del_excel():
    """LIST: DELGADO HINOSTROZA HEYDY, 52 cuotas de 25.10, saldo 1800 → 72 restantes > 52."""
    p = fin.plan_migrado(52, D("25.10"), D("1800"), fin.tasa_por_plazo(52))
    assert p.ajustado and p.n_cuotas == 72 and p.pagadas == 0
    assert p.total_pagar == D("1800.00")


def test_plan_migrado_reparte_pagadas_y_ultima_cuota():
    # 26 cuotas de 29.70 con saldo 770 → 26 restantes (25 × 29.70 = 742.50; última 27.50)
    p = fin.plan_migrado(26, D("29.70"), D("770"), fin.tasa_por_plazo(26))
    assert p.n_cuotas == 26 and p.pagadas == 0 and not p.ajustado
    assert sum(c + i for c, i in p.cuotas) == D("29.70") * 25 + D("27.50")
    # saldo menor: 26 cuotas de 12.80, saldo 266 → 21 restantes, 5 pagadas
    q = fin.plan_migrado(26, D("12.80"), D("266"), fin.tasa_por_plazo(26))
    assert q.pagadas == 5 and q.n_cuotas == 26
    restante = sum(c + i for c, i in q.cuotas[q.pagadas :])
    assert restante == D("266.00")
    cap, inte = q.cuotas[0]
    assert cap + inte == D("12.80") and cap == D("11.64")  # 12.80 / 1.10


def test_plan_migrado_rechaza_datos_invalidos():
    with pytest.raises(fin.FinanceError):
        fin.plan_migrado(26, D("0"), D("100"), D("0.10"))


def test_fechas_hacia_atras_salta_domingos():
    sabado = date(2026, 12, 12)
    lunes = date(2026, 12, 14)
    assert fin.fechas_hacia_atras(lunes, 2, fin.Frecuencia.DIARIO) == [date(2026, 12, 11), sabado]
    assert fin.fechas_hacia_atras(lunes, 2, fin.Frecuencia.SEMANAL) == [date(2026, 11, 30), date(2026, 12, 7)]


# ------------------------------------------------------------------ topes de mora
def _vencido(plan, dias=40):
    """Crédito sin ningún pago, `dias` después del vencimiento de la cuota 1."""
    return _estado(plan), plan.cuotas[0].fecha + timedelta(days=dias)


def test_sin_tope_la_mora_crece_sin_limite(plan):
    cuotas, corte = _vencido(plan)
    pend = fin.moras_pendientes(cuotas, corte)
    assert pend[1] == D("20.00")  # 40 días × 0.50
    assert fin.mora_pendiente(cuotas, corte) > D("300")


def test_tope_por_cuota(plan):
    cuotas, corte = _vencido(plan)
    pol = fin.PoliticaMora(tope_cuota=D("5"))
    pend = fin.moras_pendientes(cuotas, corte, pol)
    assert max(pend.values()) == D("5.00")
    vencidas = sum(1 for c in cuotas if c.dias_atraso(corte) >= 10)
    assert fin.mora_pendiente(cuotas, corte, pol) >= D("5") * vencidas


def test_tope_por_credito_se_reparte_desde_la_cuota_mas_antigua(plan):
    cuotas, corte = _vencido(plan)
    pol = fin.PoliticaMora(tope_credito=D("50"))
    pend = fin.moras_pendientes(cuotas, corte, pol)
    assert sum(pend.values()) == D("50.00")
    assert pend[1] == D("20.00") and pend[2] == D("19.50") and pend[3] == D("10.50") and pend[4] == 0
    # deuda y liquidación usan el tope
    assert fin.liquidacion_anticipada(cuotas, corte, pol).mora == D("50.00")
    assert fin.deuda_total(cuotas, corte, pol) == sum(c.saldo for c in cuotas) + D("50.00")


def test_tope_por_credito_cuenta_lo_ya_pagado(plan):
    cuotas, corte = _vencido(plan)
    pol = fin.PoliticaMora(tope_credito=D("50"))
    r = fin.aplicar_pago(cuotas, D("30"), corte, pol)  # todo va a mora
    assert r.mora == D("30.00")
    assert fin.mora_pendiente(cuotas, corte, pol) == D("20.00")
    # con más días de atraso el total cobrado nunca pasa el tope
    assert fin.mora_pendiente(cuotas, corte + timedelta(days=30), pol) == D("20.00")
    # condonar también consume tope (cuota 3 tiene 10.50 asignados del tope)
    cuotas[2].mora_condonada += D("5")
    assert fin.mora_pendiente(cuotas, corte, pol) == D("15.00")


def test_topes_combinados_y_tope_activado_tarde(plan):
    cuotas, corte = _vencido(plan)
    fin.aplicar_pago(cuotas, D("15"), corte)  # sin tope: 15 de mora a la cuota 1 (tenía 20)
    pol = fin.PoliticaMora(tope_cuota=D("10"), tope_credito=D("40"))
    pend = fin.moras_pendientes(cuotas, corte, pol)
    # cuota 1 ya pagó 15 > su tope de 10: no debe nada y consume 15 del tope del crédito
    assert pend[1] == 0
    assert sum(pend.values()) == D("25.00")
