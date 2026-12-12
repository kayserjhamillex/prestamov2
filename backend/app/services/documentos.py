"""Construye el contexto de los PDF de créditos (cronograma y contrato)."""

from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.time import now
from app.models import Credito, Empresa
from app.services import pdf
from app.services.config_loader import load_config

MODALIDAD = {"DIARIO": "Diario (lun. a sáb.)", "SEMANAL": "Semanal", "QUINCENAL": "Quincenal"}
MODALIDAD_CONTRATO = {
    "DIARIO": "diarias (de lunes a sábado)",
    "SEMANAL": "semanales",
    "QUINCENAL": "quincenales",
}

CONTRATO_DEFAULT = """Conste por el presente documento el contrato de préstamo de dinero que celebran, de una parte, {empresa}, con RUC {ruc}, a quien en adelante se denominará EL ACREEDOR; y de la otra parte, {cliente}, identificado(a) con DNI N.º {dni}, con domicilio en {direccion}, a quien en adelante se denominará EL DEUDOR, en los términos siguientes:

PRIMERO.- EL ACREEDOR entrega en préstamo a EL DEUDOR la suma de {monto} ({codigo}), que EL DEUDOR declara recibir a su entera satisfacción el {fecha}.

SEGUNDO.- EL DEUDOR se obliga a devolver la suma total de {total}, que incluye un interés de {interes}, en {cuotas} cuotas {modalidad} de {cuota} cada una, según el cronograma de pagos entregado y firmado, que forma parte integrante de este contrato. La última cuota vence el {fecha_fin}.

TERCERO.- La Tasa Efectiva Anual (TEA) es {tea} y la Tasa de Costo Efectivo Anual (TCEA) es {tcea}.

CUARTO.- Por cada día de atraso en el pago de una cuota se cobrará una penalidad de {mora} por cuota vencida. Los pagos se aplican primero a la mora, luego al interés y finalmente al capital de la cuota más antigua.

QUINTO.- EL DEUDOR podrá cancelar anticipadamente el saldo, en cuyo caso se aplicará la reducción de intereses no devengados conforme a la política vigente de EL ACREEDOR.

SEXTO.- La falta de pago de tres o más cuotas consecutivas faculta a EL ACREEDOR a dar por vencidos todos los plazos y exigir el pago total de la deuda.

PAGARÉ.- Debo y pagaré incondicionalmente a la orden de {empresa} la suma de {total}, en la forma y fechas indicadas en el cronograma. En caso de incumplimiento, este pagaré podrá ser protestado y ejecutado conforme a la Ley de Títulos Valores N.º 27287.

Huancayo, {fecha}."""


def _verificar_url(c: Credito) -> str:
    return f"{settings.PUBLIC_BASE_URL.rstrip('/')}/verificar/credito/{c.token_publico}"


def _base_ctx(db: Session, c: Credito) -> dict:
    emp = db.get(Empresa, 1)
    url = _verificar_url(c)
    return {
        "c": c,
        "cli": c.cliente,
        "emp": emp,
        "logo": pdf.logo_data_uri(emp.logo_path if emp else None),
        "qr": pdf.qr_data_uri(url),
        "verificar_url": url,
        "emitido": now(),
        "modalidad": MODALIDAD[c.frecuencia.value],
    }


def cronograma_html(db: Session, c: Credito) -> str:
    cfg = load_config(db)
    saldo = c.total_pagar
    filas = []
    for q in c.cuotas:
        saldo -= q.monto
        filas.append({"numero": q.numero, "fecha": q.fecha_vencimiento, "capital": q.capital,
                      "interes": q.interes, "cuota": q.monto, "saldo": saldo})  # fmt: skip
    return pdf.render_html(
        "cronograma.html",
        **_base_ctx(db, c),
        filas=filas,
        tramos=cfg.tramos,
        tope_mora=texto_tope_mora(cfg),
        tope=cfg.tope_tea,
        supera_tope=(c.tea or Decimal("0")) > cfg.tope_tea,
    )


def texto_tope_mora(cfg) -> str:
    """' (máximo S/ 15.00 por cuota y S/ 300.00 por crédito)' o '' si no hay topes."""
    partes = []
    if cfg.tope_mora_cuota:
        partes.append(f"{pdf._soles(cfg.tope_mora_cuota)} por cuota")
    if cfg.tope_mora_credito:
        partes.append(f"{pdf._soles(cfg.tope_mora_credito)} en total por el crédito")
    return f" (máximo {' y '.join(partes)})" if partes else ""


def contrato_html(db: Session, c: Credito) -> str:
    ctx = _base_ctx(db, c)
    cfg = load_config(db)
    emp = ctx["emp"]
    valores = {
        "empresa": emp.razon_social if emp else "",
        "ruc": (emp.ruc if emp else "") or "—",
        "cliente": c.cliente.nombre_completo,
        "dni": c.cliente.dni or "—",
        "direccion": c.cliente.direccion or "—",
        "monto": pdf._soles(c.capital),
        "interes": pdf._soles(c.interes_total),
        "total": pdf._soles(c.total_pagar),
        "cuotas": str(c.n_cuotas),
        "cuota": pdf._soles(c.cuota),
        "modalidad": MODALIDAD_CONTRATO[c.frecuencia.value],
        "fecha": c.fecha_desembolso.strftime("%d/%m/%Y"),
        "fecha_fin": c.fecha_fin.strftime("%d/%m/%Y"),
        "tea": pdf._pct(c.tea),
        "tcea": pdf._pct(c.tcea),
        "mora": pdf._soles(cfg.tramos[0].monto_dia) + " diarios" + texto_tope_mora(cfg),
        "codigo": c.codigo or "",
    }
    plantilla = (emp.texto_contrato if emp and emp.texto_contrato else None) or CONTRATO_DEFAULT
    return pdf.render_html(
        "contrato.html", **ctx, texto=pdf.render_texto_contrato(plantilla, valores), aval=c.cliente.aval
    )
