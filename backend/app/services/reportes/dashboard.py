"""KPIs y series del dashboard (una sola carga de créditos)."""

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import today
from app.models import CajaSesion, EstadoSesion, Pago, Rol, Usuario
from app.services import caja as caja_svc
from app.services.reportes.base import ACTIVOS, ZERO, Filtros, creditos_base, pct, zona_nombre
from app.services.reportes.consultas import TRAMOS, _cerrado_antes


def _meses_atras(d: date, n: int) -> date:
    y, m = d.year, d.month - n
    while m <= 0:
        y, m = y - 1, m + 12
    return date(y, m, 1)


def dashboard(db: Session, user: Usuario, f: Filtros) -> dict:
    hoy = today()
    ini_30 = hoy - timedelta(days=29)
    ini_12m = _meses_atras(hoy, 11)
    ini_mes = hoy.replace(day=1)
    creditos = creditos_base(db, user, f)
    activos = [c for c in creditos if c.estado in ACTIVOS]
    ids = {c.id for c in creditos}

    cartera_cap = sum((c.saldo_capital for c in activos), ZERO)
    cap_mora = sum((c.saldo_capital for c in activos if c.dias_atraso > 0), ZERO)
    cap_riesgo = sum((c.saldo_capital for c in activos if c.dias_atraso > 30), ZERO)

    programado: dict[date, Decimal] = defaultdict(lambda: ZERO)
    for c in creditos:
        for q in c.cuotas:
            if ini_30 <= q.fecha_vencimiento <= hoy and not _cerrado_antes(c, q.fecha_vencimiento):
                programado[q.fecha_vencimiento] += q.monto
    cobrado: dict[date, Decimal] = defaultdict(lambda: ZERO)
    if ids:
        for p in db.scalars(
            select(Pago).where(
                Pago.anulado.is_(False), Pago.fecha_corte.between(ini_30, hoy), Pago.credito_id.in_(ids)
            )
        ):
            cobrado[p.fecha_corte] += p.monto
    serie_cobranza = [
        {"fecha": ini_30 + timedelta(days=i), "programado": programado.get(ini_30 + timedelta(days=i), ZERO),
         "cobrado": cobrado.get(ini_30 + timedelta(days=i), ZERO)}
        for i in range(30)
    ]  # fmt: skip

    meses: dict[str, dict] = {}
    for i in range(12):
        k = _meses_atras(hoy, 11 - i).strftime("%Y-%m")
        meses[k] = {"mes": k, "capital": ZERO, "n": 0}
    for c in creditos:
        if c.fecha_desembolso >= ini_12m and not c.es_migrado:
            m = meses.get(c.fecha_desembolso.strftime("%Y-%m"))
            if m:
                m["capital"] += c.capital
                m["n"] += 1
    mes_actual = meses[hoy.strftime("%Y-%m")]

    aging = []
    for nombre, d1, d2 in TRAMOS:
        g = [c for c in activos if d1 <= c.dias_atraso <= d2]
        aging.append({"tramo": nombre, "n": len(g), "saldo_capital": sum((c.saldo_capital for c in g), ZERO)})
    por_zona: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for c in activos:
        por_zona[zona_nombre(c)] += c.saldo_capital

    sesiones_stmt = select(CajaSesion).where(CajaSesion.estado == EstadoSesion.ABIERTA)
    if user.rol == Rol.COBRADOR:
        sesiones_stmt = sesiones_stmt.where(CajaSesion.usuario_id == user.id)
    efectivo = digital = ZERO
    sesiones = list(db.scalars(sesiones_stmt))
    for s in sesiones:
        r = caja_svc.resumen(db, s)
        efectivo += r["esperado"]["EFECTIVO"]
        digital += r["esperado_digital"]

    prog_hoy = programado.get(hoy, ZERO)
    cob_hoy = cobrado.get(hoy, ZERO)
    return {
        "fecha": hoy,
        "kpis": {
            "cartera_capital": cartera_cap,
            "cartera_total": sum((c.saldo for c in activos), ZERO),
            "creditos_activos": len(activos),
            "clientes_activos": len({c.cliente_id for c in activos}),
            "mora_pct": pct(cap_mora, cartera_cap),
            "riesgo_pct": pct(cap_riesgo, cartera_cap),
            "creditos_en_mora": sum(1 for c in activos if c.dias_atraso > 0),
            "cobrado_hoy": cob_hoy,
            "programado_hoy": prog_hoy,
            "efectividad_hoy": pct(cob_hoy, prog_hoy),
            "colocado_mes": mes_actual["capital"],
            "creditos_mes": mes_actual["n"],
            "desde_mes": ini_mes,
            "caja_efectivo": efectivo,
            "caja_digital": digital,
            "cajas_abiertas": len(sesiones),
        },
        "cobranza_30d": serie_cobranza,
        "colocacion_12m": list(meses.values()),
        "aging": aging,
        "por_zona": [
            {"zona": k, "saldo_capital": v} for k, v in sorted(por_zona.items(), key=lambda x: -x[1])
        ],
    }
