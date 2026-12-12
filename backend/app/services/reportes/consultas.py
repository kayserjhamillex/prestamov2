"""Los reportes del sistema. Cada función devuelve un `Reporte` (KPIs + tablas)."""

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.time import TZ, today
from app.domain import finance as fin
from app.models import (
    CajaMovimiento,
    CategoriaGasto,
    Cliente,
    ConceptoMovimiento,
    Condonacion,
    Credito,
    Pago,
    ResultadoVisita,
    Rol,
    TipoMovimiento,
    Usuario,
    Visita,
)
from app.services import creditos as csvc
from app.services import ruta as ruta_svc
from app.services.config_loader import load_config
from app.services.reportes.base import (
    ACTIVOS,
    ZERO,
    Col,
    Filtros,
    Kpi,
    Reporte,
    Tabla,
    creditos_base,
    nombres_usuarios,
    pct,
    responsable_id,
    responsable_nombre,
    zona_nombre,
)

TRAMOS = [("Al día", 0, 0), ("1 – 8 días", 1, 8), ("9 – 30 días", 9, 30), ("31 – 60 días", 31, 60),
          ("61 – 120 días", 61, 120), ("Más de 120 días", 121, 10**6)]  # fmt: skip


def _cerrado_antes(c: Credito, fecha: date) -> bool:
    """El crédito se cerró (cancelación anticipada, refinanciación o castigo) antes de `fecha`."""
    return c.cerrado_at is not None and c.cerrado_at.astimezone(TZ).date() < fecha


def _agrupar(creditos, clave, valores) -> list[dict]:
    grupos: dict[str, dict] = {}
    for c in creditos:
        k = clave(c)
        g = grupos.setdefault(k, {"grupo": k, "n": 0} | {v: ZERO for v in valores})
        g["n"] += 1
        for v, fn in valores.items():
            g[v] += fn(c)
    return sorted(grupos.values(), key=lambda g: g["grupo"])


def _pagos(db: Session, creditos_ids: set[int], desde: date, hasta: date) -> list[Pago]:
    if not creditos_ids:
        return []
    return list(
        db.scalars(
            select(Pago)
            .where(
                Pago.anulado.is_(False),
                Pago.fecha_corte >= desde,
                Pago.fecha_corte <= hasta,
                Pago.credito_id.in_(creditos_ids),
            )  # fmt: skip
            .order_by(Pago.fecha_hora)
        )
    )


# ---------------------------------------------------------------------------- 1. Cartera
def cartera(db: Session, user: Usuario, f: Filtros) -> Reporte:
    estados = None if f.estado else ACTIVOS
    creditos = creditos_base(db, user, f, estados=estados)
    nombres = nombres_usuarios(db)
    valores = {
        "capital": lambda c: c.capital,
        "saldo_capital": lambda c: c.saldo_capital,
        "saldo_interes": lambda c: c.saldo_interes,
        "saldo": lambda c: c.saldo,
    }
    total_saldo = sum((c.saldo for c in creditos), ZERO)
    cols_grupo = lambda titulo: [  # noqa: E731
        Col("grupo", titulo), Col("n", "Créditos", "int", True), Col("capital", "Capital colocado", "money", True),
        Col("saldo_capital", "Saldo capital", "money", True), Col("saldo_interes", "Saldo interés", "money", True),
        Col("saldo", "Saldo total", "money", True), Col("participacion", "% cartera", "pct", True),
    ]  # fmt: skip

    def con_pct(filas):
        for g in filas:
            g["participacion"] = pct(g["saldo"], total_saldo)
        return filas

    detalle = [
        {
            "codigo": c.codigo, "cliente": c.cliente.nombre_completo, "zona": zona_nombre(c),
            "cobrador": responsable_nombre(c, nombres), "desembolso": c.fecha_desembolso, "capital": c.capital,
            "cuota": c.cuota, "avance": f"{c.cuotas_pagadas}/{c.n_cuotas}", "saldo_capital": c.saldo_capital,
            "saldo_interes": c.saldo_interes, "saldo": c.saldo, "atraso": c.dias_atraso, "estado": c.estado.value,
        }
        for c in creditos
    ]  # fmt: skip
    return Reporte(
        clave="cartera",
        titulo="Cartera total",
        subtitulo=f.texto(db, fechas=False) + " · al " + today().strftime("%d/%m/%Y"),
        kpis=[
            Kpi("Créditos", len(creditos), "int"),
            Kpi("Capital colocado", sum((c.capital for c in creditos), ZERO)),
            Kpi("Saldo capital", sum((c.saldo_capital for c in creditos), ZERO), tono="green"),
            Kpi("Saldo interés", sum((c.saldo_interes for c in creditos), ZERO)),
            Kpi("Saldo total", total_saldo),
        ],
        tablas=[
            Tabla(
                "Por zona", cols_grupo("Zona"), con_pct(_agrupar(creditos, zona_nombre, valores))
            ).calcular_totales(),
            Tabla(
                "Por cobrador",
                cols_grupo("Cobrador"),
                con_pct(_agrupar(creditos, lambda c: responsable_nombre(c, nombres), valores)),
            ).calcular_totales(),
            Tabla(
                "Detalle de créditos",
                [
                    Col("codigo", "Código"),
                    Col("cliente", "Cliente"),
                    Col("zona", "Zona"),
                    Col("cobrador", "Cobrador"),
                    Col("desembolso", "Desembolso", "fecha"),
                    Col("capital", "Capital", "money", True),
                    Col("cuota", "Cuota", "money"),
                    Col("avance", "Pagadas"),
                    Col("saldo_capital", "Saldo capital", "money", True),
                    Col("saldo_interes", "Saldo interés", "money", True),
                    Col("saldo", "Saldo total", "money", True),
                    Col("atraso", "Atraso", "int"),
                    Col("estado", "Estado"),
                ],
                detalle,
            ).calcular_totales(),
        ],  # fmt: skip
    )


# ---------------------------------------------------------------------------- 2. Morosidad
def morosidad(db: Session, user: Usuario, f: Filtros) -> Reporte:
    hoy = today()
    cfg = load_config(db)
    creditos = creditos_base(db, user, f, estados=ACTIVOS)
    nombres = nombres_usuarios(db)
    cartera_cap = sum((c.saldo_capital for c in creditos), ZERO)
    filas = []
    for nombre, d1, d2 in TRAMOS:
        grupo = [c for c in creditos if d1 <= c.dias_atraso <= d2]
        cap = sum((c.saldo_capital for c in grupo), ZERO)
        filas.append({
            "tramo": nombre, "n": len(grupo), "saldo_capital": cap, "participacion": pct(cap, cartera_cap),
            "saldo": sum((c.saldo for c in grupo), ZERO),
            "mora": sum((csvc.mora_pendiente(c, cfg, hoy) for c in grupo), ZERO),
        })  # fmt: skip
    en_mora = [c for c in creditos if c.dias_atraso > 0]
    cap_mora = sum((c.saldo_capital for c in en_mora), ZERO)
    cap_vencida = sum((c.saldo_capital for c in creditos if c.estado.value == "VENCIDO"), ZERO)
    cap_riesgo = sum((c.saldo_capital for c in creditos if c.dias_atraso > 30), ZERO)
    detalle = []
    for c in sorted(en_mora, key=lambda c: -c.dias_atraso):
        vencido, mora, n = ruta_svc.monto_vencido(c, hoy, cfg)
        detalle.append({
            "codigo": c.codigo, "cliente": c.cliente.nombre_completo, "celular": c.cliente.celular,
            "zona": zona_nombre(c), "cobrador": responsable_nombre(c, nombres), "atraso": c.dias_atraso,
            "cuotas": n, "vencido": vencido, "mora": mora, "saldo": c.saldo, "estado": c.estado.value,
        })  # fmt: skip
    return Reporte(
        clave="morosidad",
        titulo="Morosidad",
        subtitulo=f.texto(db, fechas=False) + " · al " + hoy.strftime("%d/%m/%Y"),
        kpis=[
            Kpi("Cartera (saldo capital)", cartera_cap),
            Kpi("Mora %", pct(cap_mora, cartera_cap), "pct", "red"),
            Kpi("Cartera vencida %", pct(cap_vencida, cartera_cap), "pct", "red"),
            Kpi("En riesgo (> 30 días) %", pct(cap_riesgo, cartera_cap), "pct", "red"),
            Kpi("Mora pendiente", sum((r["mora"] for r in filas), ZERO)),
        ],
        tablas=[
            Tabla(
                "Antigüedad de la deuda (aging)",
                [
                    Col("tramo", "Tramo"),
                    Col("n", "Créditos", "int", True),
                    Col("saldo_capital", "Saldo capital", "money", True),
                    Col("participacion", "% cartera", "pct", True),
                    Col("saldo", "Saldo total", "money", True),
                    Col("mora", "Mora pendiente", "money", True),
                ],
                filas,
            ).calcular_totales(),
            Tabla(
                "Créditos con atraso",
                [
                    Col("codigo", "Código"),
                    Col("cliente", "Cliente"),
                    Col("celular", "Celular"),
                    Col("zona", "Zona"),
                    Col("cobrador", "Cobrador"),
                    Col("atraso", "Días", "int"),
                    Col("cuotas", "Cuotas venc.", "int"),
                    Col("vencido", "Vencido", "money", True),
                    Col("mora", "Mora", "money", True),
                    Col("saldo", "Saldo total", "money", True),
                    Col("estado", "Estado"),
                ],
                detalle,
            ).calcular_totales(),
        ],  # fmt: skip
        nota="Mora % = saldo capital de créditos con al menos 1 día de atraso / saldo capital total. "
        "Vencida = créditos cuya última cuota ya venció. En riesgo = más de 30 días de atraso.",
    )


# ---------------------------------------------------------------------------- 3. Cobranza diaria
def cobranza(db: Session, user: Usuario, f: Filtros) -> Reporte:
    creditos = creditos_base(db, user, f)
    nombres = nombres_usuarios(db)
    por_id = {c.id: c for c in creditos}
    prog_dia: dict[date, Decimal] = defaultdict(lambda: ZERO)
    prog_cred: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for c in creditos:
        for q in c.cuotas:
            if f.desde <= q.fecha_vencimiento <= f.hasta and not _cerrado_antes(c, q.fecha_vencimiento):
                prog_dia[q.fecha_vencimiento] += q.monto
                prog_cred[c.id] += q.monto
    pagos = _pagos(db, set(por_id), f.desde, f.hasta)
    cob_dia: dict[date, Decimal] = defaultdict(lambda: ZERO)
    n_dia: dict[date, int] = defaultdict(int)
    cob_cred: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for p in pagos:
        cob_dia[p.fecha_corte] += p.monto
        n_dia[p.fecha_corte] += 1
        cob_cred[p.credito_id] += p.monto

    def grupo(clave_fn):
        g: dict[str, dict] = {}
        for cid in set(prog_cred) | set(cob_cred):
            k = clave_fn(por_id[cid])
            row = g.setdefault(k, {"grupo": k, "programado": ZERO, "cobrado": ZERO})
            row["programado"] += prog_cred.get(cid, ZERO)
            row["cobrado"] += cob_cred.get(cid, ZERO)
        for row in g.values():
            row["efectividad"] = pct(row["cobrado"], row["programado"])
        return sorted(g.values(), key=lambda r: r["grupo"])

    total_prog = sum(prog_dia.values(), ZERO)
    total_cob = sum(cob_dia.values(), ZERO)
    dias = sorted(set(prog_dia) | set(cob_dia))
    por_dia = [{"fecha": d, "programado": prog_dia.get(d, ZERO), "cobrado": cob_dia.get(d, ZERO),
                "efectividad": pct(cob_dia.get(d, ZERO), prog_dia.get(d, ZERO)), "pagos": n_dia.get(d, 0)} for d in dias]  # fmt: skip
    cols_g = lambda t: [Col("grupo", t), Col("programado", "Programado", "money", True),  # noqa: E731
                        Col("cobrado", "Cobrado", "money", True), Col("efectividad", "Efectividad", "pct")]  # fmt: skip
    detalle = [{
        "comprobante": p.comprobante, "fecha": p.fecha_corte, "cliente": por_id[p.credito_id].cliente.nombre_completo,
        "credito": por_id[p.credito_id].codigo, "cobrador": nombres.get(p.cobrador_id, ""), "medio": p.medio.value,
        "mora": p.aplicado_mora, "monto": p.monto,
    } for p in pagos]  # fmt: skip
    return Reporte(
        clave="cobranza",
        titulo="Cobranza diaria",
        subtitulo=f.texto(db),
        kpis=[
            Kpi("Programado", total_prog),
            Kpi("Cobrado", total_cob, tono="green"),
            Kpi("Efectividad", pct(total_cob, total_prog), "pct"),
            Kpi("Pagos", len(pagos), "int"),
            Kpi("Mora cobrada", sum((p.aplicado_mora for p in pagos), ZERO)),
        ],
        tablas=[
            Tabla(
                "Por cobrador", cols_g("Cobrador"), grupo(lambda c: responsable_nombre(c, nombres))
            ).calcular_totales(efectividad=pct(total_cob, total_prog)),
            Tabla("Por zona", cols_g("Zona"), grupo(zona_nombre)).calcular_totales(
                efectividad=pct(total_cob, total_prog)
            ),
            Tabla(
                "Por día",
                [
                    Col("fecha", "Fecha", "fecha"),
                    Col("programado", "Programado", "money", True),
                    Col("cobrado", "Cobrado", "money", True),
                    Col("efectividad", "Efectividad", "pct"),
                    Col("pagos", "Pagos", "int", True),
                ],
                por_dia,
            ).calcular_totales(efectividad=pct(total_cob, total_prog)),
            Tabla(
                "Pagos del periodo",
                [
                    Col("comprobante", "Comprobante"),
                    Col("fecha", "Fecha", "fecha"),
                    Col("cliente", "Cliente"),
                    Col("credito", "Crédito"),
                    Col("cobrador", "Cobró"),
                    Col("medio", "Medio"),
                    Col("mora", "Mora", "money", True),
                    Col("monto", "Monto", "money", True),
                ],
                detalle,
            ).calcular_totales(),
        ],  # fmt: skip
        nota="Programado = cuotas que vencen en el periodo. Cobrado incluye pagos de atrasos y adelantos, "
        "por eso la efectividad puede superar el 100 %.",
    )


# ---------------------------------------------------------------------------- 4. Proyección
def proyeccion(db: Session, user: Usuario, f: Filtros) -> Reporte:
    hoy = today()
    cfg = load_config(db)
    dias = 30 if f.dias > 7 else 7
    fin = hoy + timedelta(days=dias)
    creditos = creditos_base(db, user, f, estados=ACTIVOS)
    nombres = nombres_usuarios(db)
    por_dia: dict[date, dict] = {}
    por_cob: dict[str, Decimal] = defaultdict(lambda: ZERO)
    por_zona: dict[str, Decimal] = defaultdict(lambda: ZERO)
    atrasado = ZERO
    for c in creditos:
        v, m, _ = ruta_svc.monto_vencido(c, hoy, cfg)
        atrasado += v + m
        for q in c.cuotas:
            if hoy < q.fecha_vencimiento <= fin and q.saldo > 0:
                d = por_dia.setdefault(
                    q.fecha_vencimiento, {"fecha": q.fecha_vencimiento, "cuotas": 0, "monto": ZERO}
                )
                d["cuotas"] += 1
                d["monto"] += q.saldo
                por_cob[responsable_nombre(c, nombres)] += q.saldo
                por_zona[zona_nombre(c)] += q.saldo
    filas_dia = sorted(por_dia.values(), key=lambda r: r["fecha"])
    acum = ZERO
    for r in filas_dia:
        acum += r["monto"]
        r["acumulado"] = acum
    total = sum((r["monto"] for r in filas_dia), ZERO)
    return Reporte(
        clave="proyeccion",
        titulo=f"Proyección de cobranza · próximos {dias} días",
        subtitulo=f.texto(db, fechas=False) + f" · del {hoy + timedelta(days=1):%d/%m/%Y} al {fin:%d/%m/%Y}",
        kpis=[
            Kpi(f"Por vencer en {dias} días", total, tono="green"),
            Kpi("Atrasado a hoy (con mora)", atrasado, tono="red"),
            Kpi("Total por gestionar", total + atrasado),
            Kpi("Promedio diario", (total / dias).quantize(Decimal("0.01"))),
        ],
        tablas=[
            Tabla(
                "Por día",
                [
                    Col("fecha", "Fecha", "fecha"),
                    Col("cuotas", "Cuotas", "int", True),
                    Col("monto", "Monto", "money", True),
                    Col("acumulado", "Acumulado", "money"),
                ],
                filas_dia,
            ).calcular_totales(),
            Tabla(
                "Por cobrador",
                [Col("grupo", "Cobrador"), Col("monto", "Monto", "money", True)],
                [{"grupo": k, "monto": v} for k, v in sorted(por_cob.items())],
            ).calcular_totales(),
            Tabla(
                "Por zona",
                [Col("grupo", "Zona"), Col("monto", "Monto", "money", True)],
                [{"grupo": k, "monto": v} for k, v in sorted(por_zona.items())],
            ).calcular_totales(),
        ],  # fmt: skip
    )


# ---------------------------------------------------------------------------- 5. Colocaciones
def colocaciones(db: Session, user: Usuario, f: Filtros) -> Reporte:
    todos = creditos_base(db, user, f, con_cuotas=False)
    creditos = [c for c in todos if f.desde <= c.fecha_desembolso <= f.hasta]
    nombres = nombres_usuarios(db)
    primeros = dict(
        db.execute(select(Credito.cliente_id, func.min(Credito.id)).group_by(Credito.cliente_id)).all()
    )

    def tipo(c: Credito) -> str:
        if c.credito_origen_id:
            return "Renovación"
        return "Nuevo" if primeros.get(c.cliente_id) == c.id else "Recurrente"

    por_mes = (f.hasta - f.desde).days > 62
    periodo = (
        (lambda c: c.fecha_desembolso.strftime("%Y-%m"))
        if por_mes
        else (lambda c: c.fecha_desembolso.isoformat())
    )
    valores = {"capital": lambda c: c.capital, "entregado": lambda c: c.monto_entregado,
               "refinanciado": lambda c: c.saldo_refinanciado}  # fmt: skip
    cols = lambda t: [Col("grupo", t), Col("n", "Créditos", "int", True), Col("capital", "Capital", "money", True),  # noqa: E731
                      Col("entregado", "Entregado", "money", True), Col("refinanciado", "Refinanciado", "money", True)]  # fmt: skip
    detalle = [{
        "codigo": c.codigo, "fecha": c.fecha_desembolso, "cliente": c.cliente.nombre_completo, "tipo": tipo(c),
        "zona": zona_nombre(c), "cobrador": responsable_nombre(c, nombres), "plazo": f"{c.n_cuotas} {c.frecuencia.value.lower()}",
        "capital": c.capital, "entregado": c.monto_entregado, "cuota": c.cuota, "estado": c.estado.value,
    } for c in creditos]  # fmt: skip
    return Reporte(
        clave="colocaciones",
        titulo="Colocaciones",
        subtitulo=f.texto(db),
        kpis=[
            Kpi("Créditos", len(creditos), "int"),
            Kpi("Capital colocado", sum((c.capital for c in creditos), ZERO), tono="green"),
            Kpi("Efectivo entregado", sum((c.monto_entregado for c in creditos), ZERO)),
            Kpi("Renovaciones", sum(1 for c in creditos if c.credito_origen_id), "int"),
            Kpi("Clientes nuevos", sum(1 for c in creditos if tipo(c) == "Nuevo"), "int"),
        ],
        tablas=[
            Tabla(
                "Por mes" if por_mes else "Por día", cols("Periodo"), _agrupar(creditos, periodo, valores)
            ).calcular_totales(),
            Tabla("Por tipo", cols("Tipo"), _agrupar(creditos, tipo, valores)).calcular_totales(),
            Tabla(
                "Por cobrador",
                cols("Cobrador"),
                _agrupar(creditos, lambda c: responsable_nombre(c, nombres), valores),
            ).calcular_totales(),
            Tabla(
                "Detalle",
                [
                    Col("codigo", "Código"),
                    Col("fecha", "Fecha", "fecha"),
                    Col("cliente", "Cliente"),
                    Col("tipo", "Tipo"),
                    Col("zona", "Zona"),
                    Col("cobrador", "Cobrador"),
                    Col("plazo", "Plazo"),
                    Col("capital", "Capital", "money", True),
                    Col("entregado", "Entregado", "money", True),
                    Col("cuota", "Cuota", "money"),
                    Col("estado", "Estado"),
                ],
                detalle,
            ).calcular_totales(),
        ],  # fmt: skip
        nota="Nuevo = primer crédito del cliente. Renovación = crédito que canceló uno anterior. "
        "Recurrente = cliente que ya tuvo créditos.",
    )


# ---------------------------------------------------------------------------- 6. Rentabilidad
def rentabilidad(db: Session, user: Usuario, f: Filtros) -> Reporte:
    creditos = creditos_base(db, user, f)
    ids = {c.id for c in creditos}
    mes = lambda d: d.strftime("%Y-%m")  # noqa: E731
    filas: dict[str, dict] = {}

    def row(k: str) -> dict:
        return filas.setdefault(k, {"mes": k} | {x: ZERO for x in (
            "devengado", "interes", "mora", "descuento", "condonado", "castigo", "gastos")})  # fmt: skip

    for c in creditos:
        for q in c.cuotas:
            if f.desde <= q.fecha_vencimiento <= f.hasta and not _cerrado_antes(c, q.fecha_vencimiento):
                row(mes(q.fecha_vencimiento))["devengado"] += q.interes
    for c in creditos:  # pérdida en base caja: capital no recuperado al castigar
        if c.estado.value == "CASTIGADO" and c.cerrado_at is not None:
            d = c.cerrado_at.astimezone(TZ).date()
            if f.desde <= d <= f.hasta:
                row(mes(d))["castigo"] += c.saldo_capital
    for p in _pagos(db, ids, f.desde, f.hasta):
        r = row(mes(p.fecha_corte))
        r["interes"] += p.aplicado_interes
        r["mora"] += p.aplicado_mora
        r["descuento"] += p.descuento

    def en_rango(col):
        return (
            func.date(func.timezone("America/Lima", col))
            if db.bind.dialect.name == "postgresql"
            else func.date(col)
        )

    if ids:
        for fecha, monto in db.execute(
            select(Condonacion.fecha, Condonacion.monto).where(
                Condonacion.credito_id.in_(ids), en_rango(Condonacion.fecha).between(f.desde, f.hasta))
        ):  # fmt: skip
            row(mes(fecha.astimezone(TZ)))["condonado"] += monto
    gastos_stmt = (
        select(CajaMovimiento.fecha, CajaMovimiento.monto, CajaMovimiento.categoria_id)
        .where(CajaMovimiento.concepto == ConceptoMovimiento.GASTO, CajaMovimiento.tipo == TipoMovimiento.EGRESO,
               en_rango(CajaMovimiento.fecha).between(f.desde, f.hasta))
    )  # fmt: skip
    if f.cobrador_id:
        gastos_stmt = gastos_stmt.where(CajaMovimiento.usuario_id == f.cobrador_id)
    cats = {c.id: c.nombre for c in db.scalars(select(CategoriaGasto))}
    por_cat: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for fecha, monto, cat in db.execute(gastos_stmt):
        row(mes(fecha.astimezone(TZ)))["gastos"] += monto
        por_cat[cats.get(cat, "Sin categoría")] += monto
    for r in filas.values():
        r["resultado"] = r["interes"] + r["mora"] - r["gastos"] - r["castigo"]
    lista = sorted(filas.values(), key=lambda r: r["mes"])
    t = {k: sum((r[k] for r in lista), ZERO) for k in ("devengado", "interes", "mora", "descuento", "condonado", "castigo", "gastos", "resultado")}  # fmt: skip
    return Reporte(
        clave="rentabilidad",
        titulo="Rentabilidad",
        subtitulo=f.texto(db),
        kpis=[
            Kpi("Interés devengado", t["devengado"]),
            Kpi("Interés cobrado", t["interes"], tono="green"),
            Kpi("Mora cobrada", t["mora"], tono="green"),
            Kpi("Mora condonada", t["condonado"], tono="red"),
            Kpi("Castigos", t["castigo"], tono="red"),
            Kpi("Gastos operativos", t["gastos"], tono="red"),
            Kpi("Resultado", t["resultado"], tono="green" if t["resultado"] >= 0 else "red"),
        ],
        tablas=[
            Tabla(
                "Por mes",
                [
                    Col("mes", "Mes"),
                    Col("devengado", "Interés devengado", "money", True),
                    Col("interes", "Interés cobrado", "money", True),
                    Col("mora", "Mora cobrada", "money", True),
                    Col("descuento", "Desc. anticipado", "money", True),
                    Col("condonado", "Mora condonada", "money", True),
                    Col("castigo", "Castigos (capital)", "money", True),
                    Col("gastos", "Gastos", "money", True),
                    Col("resultado", "Resultado", "money", True),
                ],
                lista,
            ).calcular_totales(),
            Tabla(
                "Gastos por categoría",
                [Col("categoria", "Categoría"), Col("monto", "Monto", "money", True)],
                [{"categoria": k, "monto": v} for k, v in sorted(por_cat.items(), key=lambda x: -x[1])],
            ).calcular_totales(),
        ],  # fmt: skip
        nota="Interés devengado = interés de las cuotas que vencen en el periodo. "
        "Resultado = interés cobrado + mora cobrada − gastos − castigos (no incluye costo de fondeo).",
    )


# ---------------------------------------------------------------------------- 7. Ranking de clientes
def ranking(db: Session, user: Usuario, f: Filtros) -> Reporte:
    hoy = today()
    creditos = creditos_base(db, user, f)
    stats: dict[int, dict] = {}
    for c in creditos:
        cli = c.cliente
        s = stats.setdefault(cli.id, {
            "cliente": cli.nombre_completo, "celular": cli.celular, "zona": zona_nombre(c), "creditos": 0,
            "vencidas": 0, "a_tiempo": 0, "con_atraso": 0, "pendientes": 0, "mora_pagada": ZERO, "atraso": 0,
            "activo": False, "calificacion": cli.calificacion.value,
        })  # fmt: skip
        s["creditos"] += 1
        s["atraso"] = max(s["atraso"], c.dias_atraso if c.estado in ACTIVOS else 0)
        s["activo"] = s["activo"] or c.estado in ACTIVOS
        migrado_el = c.created_at.astimezone(TZ).date() if c.es_migrado and c.created_at else None
        for q in c.cuotas:
            s["mora_pagada"] += q.mora_pagada
            if q.fecha_vencimiento > hoy:
                continue
            if migrado_el and q.fecha_vencimiento < migrado_el:
                continue  # pagada antes de migrar: no se sabe si fue puntual
            if c.estado.value in ("REFINANCIADO", "CASTIGADO") and q.fecha_pago is None:
                continue
            s["vencidas"] += 1
            if q.fecha_pago is None:
                s["pendientes"] += 1
            elif q.fecha_pago <= q.fecha_vencimiento:
                s["a_tiempo"] += 1
            else:
                s["con_atraso"] += 1
    filas = [
        s | {"puntualidad": pct(s["a_tiempo"], s["vencidas"])} for s in stats.values() if s["vencidas"] >= 5
    ]
    for s in filas:
        s["renovar"] = "Sí" if s["puntualidad"] >= Decimal("0.9") and s["atraso"] == 0 else ""
    cols = [Col("cliente", "Cliente"), Col("celular", "Celular"), Col("zona", "Zona"), Col("creditos", "Créditos", "int"),
            Col("vencidas", "Cuotas vencidas", "int"), Col("a_tiempo", "A tiempo", "int"),
            Col("con_atraso", "Con atraso", "int"), Col("pendientes", "Impagas", "int"),
            Col("puntualidad", "Puntualidad", "pct"), Col("atraso", "Atraso actual", "int"),
            Col("mora_pagada", "Mora pagada", "money"), Col("calificacion", "Calificación"),
            Col("renovar", "Apto renovar")]  # fmt: skip
    mejores = sorted(filas, key=lambda s: (-s["puntualidad"], s["atraso"], -s["vencidas"]))[: f.limite]
    peores = sorted(filas, key=lambda s: (s["puntualidad"], -s["atraso"], -s["pendientes"]))[: f.limite]
    return Reporte(
        clave="ranking",
        titulo="Ranking de clientes",
        subtitulo=f.texto(db, fechas=False) + f" · top {f.limite}",
        kpis=[
            Kpi("Clientes evaluados", len(filas), "int"),
            Kpi("Aptos para renovar", sum(1 for s in filas if s["renovar"]), "int", "green"),
            Kpi(
                "Puntualidad promedio",
                pct(sum(s["a_tiempo"] for s in filas), sum(s["vencidas"] for s in filas)),
                "pct",
            ),
        ],
        tablas=[Tabla("Mejores pagadores", cols, mejores), Tabla("Peores pagadores", cols, peores)],
        nota="Puntualidad = cuotas pagadas hasta su fecha de vencimiento / cuotas vencidas. "
        "Se evalúan clientes con al menos 5 cuotas vencidas. Apto renovar = puntualidad ≥ 90 % y sin atraso.",
    )


# ---------------------------------------------------------------------------- 8. Estado de cuenta
def estado_cuenta(db: Session, user: Usuario, cliente: Cliente) -> Reporte:
    hoy = today()
    cfg = load_config(db)
    from app.api.v1.creditos import scope_creditos

    creditos = list(
        db.scalars(
            scope_creditos(select(Credito), user)
            .where(Credito.cliente_id == cliente.id)
            .options(selectinload(Credito.cuotas))
            .order_by(Credito.fecha_desembolso.desc())
        ).unique()
    )
    activos = [c for c in creditos if c.estado in ACTIVOS]
    deuda = sum((c.saldo for c in activos), ZERO)
    mora = sum((csvc.mora_pendiente(c, cfg, hoy) for c in activos), ZERO)
    tablas = [
        Tabla("Créditos", [
            Col("codigo", "Código"), Col("desembolso", "Desembolso", "fecha"), Col("capital", "Capital", "money"),
            Col("total", "Total a pagar", "money"), Col("cuota", "Cuota", "money"), Col("avance", "Pagadas"),
            Col("saldo", "Saldo", "money", True), Col("atraso", "Atraso", "int"), Col("estado", "Estado"),
        ], [{"codigo": c.codigo, "desembolso": c.fecha_desembolso, "capital": c.capital, "total": c.total_pagar,
             "cuota": c.cuota, "avance": f"{c.cuotas_pagadas}/{c.n_cuotas}", "saldo": c.saldo if c.estado in ACTIVOS else ZERO,
             "atraso": c.dias_atraso if c.estado in ACTIVOS else 0, "estado": c.estado.value} for c in creditos],
        ).calcular_totales(),
    ]  # fmt: skip
    for c in activos:
        estados = csvc.to_estado(c.cuotas)
        mora_cuota = fin.moras_pendientes(estados, hoy, cfg.mora)
        tablas.append(
            Tabla(f"Cronograma {c.codigo}", [
                Col("numero", "N.º", "int"), Col("fecha", "Vence", "fecha"), Col("cuota", "Cuota", "money", True),
                Col("pagado", "Pagado", "money", True), Col("saldo", "Saldo", "money", True),
                Col("mora", "Mora pend.", "money", True), Col("fecha_pago", "Pagada el", "fecha"), Col("estado", "Estado"),
            ], [{"numero": e.numero, "fecha": e.fecha, "cuota": e.capital + e.interes,
                 "pagado": e.capital_pagado + e.interes_pagado, "saldo": e.saldo,
                 "mora": mora_cuota[e.id], "fecha_pago": e.fecha_pago,
                 "estado": "PAGADA" if e.pagada else ("VENCIDA" if e.fecha < hoy else "PENDIENTE")}
                for e in estados]).calcular_totales()
        )  # fmt: skip
    pagos = list(
        db.scalars(
            select(Pago)
            .where(Pago.credito_id.in_([c.id for c in creditos] or [0]))
            .order_by(Pago.fecha_hora.desc())
        )
    )
    codigos = {c.id: c.codigo for c in creditos}
    tablas.append(
        Tabla("Pagos", [
            Col("comprobante", "Comprobante"), Col("fecha", "Fecha", "fecha"), Col("credito", "Crédito"),
            Col("medio", "Medio"), Col("mora", "Mora", "money", True), Col("interes", "Interés", "money", True),
            Col("capital", "Capital", "money", True), Col("monto", "Monto", "money", True), Col("estado", "Estado"),
        ], [{"comprobante": p.comprobante, "fecha": p.fecha_corte, "credito": codigos.get(p.credito_id),
             "medio": p.medio.value, "mora": ZERO if p.anulado else p.aplicado_mora,
             "interes": ZERO if p.anulado else p.aplicado_interes, "capital": ZERO if p.anulado else p.aplicado_capital,
             "monto": ZERO if p.anulado else p.monto, "estado": "ANULADO" if p.anulado else "VÁLIDO"} for p in pagos],
        ).calcular_totales()
    )  # fmt: skip
    return Reporte(
        clave="estado-cuenta",
        titulo=f"Estado de cuenta · {cliente.nombre_completo}",
        subtitulo=f"DNI {cliente.dni or '—'} · {cliente.direccion or 'sin dirección'} · al {hoy:%d/%m/%Y}",
        kpis=[
            Kpi("Créditos activos", len(activos), "int"),
            Kpi("Deuda total", deuda),
            Kpi("Mora pendiente", mora, tono="red" if mora else None),
            Kpi("Total a cancelar hoy", deuda + mora),
            Kpi("Calificación", cliente.calificacion.value, "texto"),
        ],
        tablas=tablas,
    )


# ---------------------------------------------------------------------------- 9. Productividad del cobrador
def productividad(db: Session, user: Usuario, f: Filtros) -> Reporte:
    usuarios = {u.id: u for u in db.scalars(select(Usuario))}
    pagos_stmt = select(Pago).where(Pago.anulado.is_(False), Pago.fecha_corte.between(f.desde, f.hasta))
    visitas_stmt = select(Visita).where(Visita.fecha.between(f.desde, f.hasta))
    promesas_stmt = select(Visita).where(Visita.fecha_promesa.between(f.desde, f.hasta))
    if f.cobrador_id:
        pagos_stmt = pagos_stmt.where(Pago.cobrador_id == f.cobrador_id)
        visitas_stmt = visitas_stmt.where(Visita.cobrador_id == f.cobrador_id)
        promesas_stmt = promesas_stmt.where(Visita.cobrador_id == f.cobrador_id)
    filas: dict[int, dict] = {}

    def row(uid: int) -> dict:
        return filas.setdefault(uid, {
            "cobrador": usuarios[uid].nombre if uid in usuarios else str(uid), "cartera": 0, "visitas": 0,
            "con_pago": 0, "no_pago": 0, "pagos": 0, "cobrado": ZERO, "promesas": 0, "cumplidas": 0, "incumplidas": 0,
        })  # fmt: skip

    activos = creditos_base(db, user, f, estados=ACTIVOS, con_cuotas=False)
    for c in activos:
        rid = responsable_id(c)
        if rid:
            row(rid)["cartera"] += 1
    for p in db.scalars(pagos_stmt):
        r = row(p.cobrador_id)
        r["pagos"] += 1
        r["cobrado"] += p.monto
    for v in db.scalars(visitas_stmt):
        r = row(v.cobrador_id)
        r["visitas"] += 1
        if v.resultado == ResultadoVisita.NO_PAGO:
            r["no_pago"] += 1
        else:
            r["con_pago"] += 1
    for v in db.scalars(promesas_stmt):
        r = row(v.cobrador_id)
        r["promesas"] += 1
        if v.promesa_cumplida is True:
            r["cumplidas"] += 1
        elif v.promesa_cumplida is False:
            r["incumplidas"] += 1
    if user.rol == Rol.COBRADOR:
        filas = {k: v for k, v in filas.items() if k == user.id}
    for r in filas.values():
        r["efectividad"] = pct(r["con_pago"], r["visitas"])
        r["cumplimiento"] = pct(r["cumplidas"], r["cumplidas"] + r["incumplidas"])
    lista = sorted(filas.values(), key=lambda r: -r["cobrado"])
    tot = lambda k: sum((r[k] for r in lista), 0)  # noqa: E731
    return Reporte(
        clave="productividad",
        titulo="Productividad del cobrador",
        subtitulo=f.texto(db),
        kpis=[
            Kpi("Cobrado", sum((r["cobrado"] for r in lista), ZERO), tono="green"),
            Kpi("Visitas", tot("visitas"), "int"),
            Kpi("Efectividad de visitas", pct(tot("con_pago"), tot("visitas")), "pct"),
            Kpi("Promesas cumplidas", pct(tot("cumplidas"), tot("cumplidas") + tot("incumplidas")), "pct"),
        ],
        tablas=[
            Tabla(
                "Por cobrador",
                [
                    Col("cobrador", "Cobrador"),
                    Col("cartera", "Créditos a cargo", "int", True),
                    Col("visitas", "Visitas", "int", True),
                    Col("con_pago", "Con pago", "int", True),
                    Col("no_pago", "No pagó", "int", True),
                    Col("efectividad", "Efectividad", "pct"),
                    Col("pagos", "Pagos", "int", True),
                    Col("cobrado", "Cobrado", "money", True),
                    Col("promesas", "Promesas", "int", True),
                    Col("cumplidas", "Cumplidas", "int", True),
                    Col("incumplidas", "Incumplidas", "int", True),
                    Col("cumplimiento", "% cumplimiento", "pct"),
                ],
                lista,
            ).calcular_totales(),
        ],  # fmt: skip
        nota="Visitas registradas desde la ruta. Promesas: las que vencen en el periodo; "
        "las aún vigentes no cuentan como cumplidas ni incumplidas.",
    )


REPORTES = {
    "cartera": cartera,
    "morosidad": morosidad,
    "cobranza": cobranza,
    "proyeccion": proyeccion,
    "colocaciones": colocaciones,
    "rentabilidad": rentabilidad,
    "ranking": ranking,
    "productividad": productividad,
}

# Catálogo para el frontend: filtros que aplica cada reporte y roles permitidos.
TODOS = ("ADMIN", "CAJERO", "ANALISTA", "COBRADOR")
CATALOGO = [
    {"clave": "cartera", "titulo": "Cartera total", "descripcion": "Créditos, capital colocado y saldos por zona y cobrador",
     "fechas": False, "estado": True, "roles": TODOS},
    {"clave": "morosidad", "titulo": "Morosidad", "descripcion": "Mora %, cartera vencida, en riesgo y aging por tramos",
     "fechas": False, "estado": False, "roles": TODOS},
    {"clave": "cobranza", "titulo": "Cobranza diaria", "descripcion": "Programado vs. cobrado y efectividad",
     "fechas": True, "estado": False, "roles": TODOS},
    {"clave": "proyeccion", "titulo": "Proyección de cobranza", "descripcion": "Lo que se debe cobrar en los próximos 7 o 30 días",
     "fechas": False, "estado": False, "dias": True, "roles": TODOS},
    {"clave": "colocaciones", "titulo": "Colocaciones", "descripcion": "Desembolsos, renovaciones y clientes nuevos",
     "fechas": True, "estado": False, "roles": ("ADMIN", "CAJERO", "ANALISTA")},
    {"clave": "rentabilidad", "titulo": "Rentabilidad", "descripcion": "Interés devengado vs. cobrado, mora, condonaciones, castigos y gastos",
     "fechas": True, "estado": False, "roles": ("ADMIN", "ANALISTA")},
    {"clave": "ranking", "titulo": "Ranking de clientes", "descripcion": "Mejores y peores pagadores; candidatos a renovación",
     "fechas": False, "estado": False, "limite": True, "roles": ("ADMIN", "CAJERO", "ANALISTA")},
    {"clave": "productividad", "titulo": "Productividad del cobrador", "descripcion": "Visitas, cobranza y promesas cumplidas",
     "fechas": True, "estado": False, "roles": TODOS},
]  # fmt: skip
