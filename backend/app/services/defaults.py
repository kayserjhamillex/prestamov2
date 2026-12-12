"""Valores iniciales de configuración (idempotente). Replican la operación del Excel."""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.models import (
    CategoriaGasto,
    Denominacion,
    Empresa,
    Feriado,
    Frecuencia,
    Parametro,
    PlanCredito,
    Rol,
    SerieComprobante,
    TramoMora,
    Usuario,
)

DEFAULT_PARAMS: dict[str, tuple[object, str]] = {
    "tasa_base": ("0.10", "Interés flat por cada bloque de cuotas_base (0.10 = 10 %)"),
    "cuotas_base": (26, "Número de cuotas al que corresponde la tasa_base"),
    "redondeo_paso": ("0.10", "Paso de redondeo de capital e interés por cuota"),
    "redondeo_modo": ("CEIL", "CEIL (hacia arriba, como el Excel) o HALF_UP"),
    "tope_tea_referencial": ("3.00", "Tope de TEA referencial (3.00 = 300 %). Ver BCRP"),
    "pago_anticipado_habilitado": (True, "Permite pago anticipado total con descuento"),
    "pago_anticipado_descuento": ("1.00", "% del interés no devengado que se descuenta (1.00 = 100 %)"),
    "sbs_rangos": (
        {"NORMAL": 8, "CPP": 30, "DEFICIENTE": 60, "DUDOSO": 120},
        "Días máximos de atraso por calificación; más de DUDOSO = PERDIDA",
    ),
    "dias_gracia_mora": (0, "Días de gracia antes de cobrar mora"),
    "tope_mora_cuota": ("0", "Mora máxima que acumula una cuota, en S/ (0 = sin tope)"),
    "tope_mora_credito": ("0", "Mora máxima de todo el crédito, en S/ (0 = sin tope)"),
    "alerta_atraso_dias": (3, "Alertar clientes con más de N días de atraso"),
    "alerta_por_terminar_cuotas": (3, "Créditos con N cuotas o menos pendientes = candidatos a renovación"),
    "whatsapp_webhook_url": (
        "",
        "Webhook (N8N / WhatsApp Cloud API) para recordatorios; vacío = solo links wa.me",
    ),
    "plantilla_vence_hoy": (
        "Hola {cliente}, le recordamos que hoy vence su cuota de {monto} del crédito {codigo}. Gracias. {empresa}",
        "Recordatorio de cuota del día. Variables: {cliente} {monto} {codigo} {dias} {cuotas} {empresa}",
    ),
    "plantilla_atraso": (
        "Hola {cliente}, su crédito {codigo} tiene {dias} días de atraso. Monto pendiente: {monto} "
        "(incluye mora). Por favor regularice su pago. {empresa}",
        "Recordatorio de atraso. Variables: {cliente} {monto} {codigo} {dias} {cuotas} {empresa}",
    ),
    "plantilla_renovacion": (
        "Hola {cliente}, le quedan {cuotas} cuota(s) de su crédito {codigo}. Por su historial puede "
        "renovar su crédito. Consúltenos. {empresa}",
        "Oferta de renovación. Variables: {cliente} {monto} {codigo} {dias} {cuotas} {empresa}",
    ),
}

DIARIO_PLAZOS = [26, 39, 52, 78, 104]
SEMANAL_PLAZOS = [4, 8, 12, 16]
QUINCENAL_PLAZOS = [2, 4, 6, 8]
DENOMINACIONES = [
    ("200", "BILLETE"), ("100", "BILLETE"), ("50", "BILLETE"), ("20", "BILLETE"), ("10", "BILLETE"),
    ("5", "MONEDA"), ("2", "MONEDA"), ("1", "MONEDA"), ("0.50", "MONEDA"), ("0.20", "MONEDA"),
    ("0.10", "MONEDA"),
]  # fmt: skip
FERIADOS_2026 = [
    ("2026-01-01", "Año Nuevo"), ("2026-04-02", "Jueves Santo"), ("2026-04-03", "Viernes Santo"),
    ("2026-05-01", "Día del Trabajo"), ("2026-06-07", "Batalla de Arica"), ("2026-06-29", "San Pedro y San Pablo"),
    ("2026-07-23", "Día de la Fuerza Aérea"), ("2026-07-28", "Fiestas Patrias"), ("2026-07-29", "Fiestas Patrias"),
    ("2026-08-06", "Batalla de Junín"), ("2026-08-30", "Santa Rosa de Lima"), ("2026-10-08", "Combate de Angamos"),
    ("2026-11-01", "Todos los Santos"), ("2026-12-08", "Inmaculada Concepción"), ("2026-12-09", "Batalla de Ayacucho"),
    ("2026-12-25", "Navidad"),
]  # fmt: skip


def tasa_para(n_cuotas: int, frecuencia: Frecuencia) -> Decimal:
    """Tasa total por defecto: 10 % cada 26 días hábiles de plazo."""
    dias_por_cuota = {Frecuencia.DIARIO: 1, Frecuencia.SEMANAL: 6, Frecuencia.QUINCENAL: 13}[frecuencia]
    return (Decimal("0.10") * n_cuotas * dias_por_cuota / 26).quantize(Decimal("0.000001"))


def ensure_defaults(db: Session) -> None:
    from datetime import date

    if db.get(Empresa, 1) is None:
        db.add(Empresa(id=1, razon_social="CrediDiario S.A.C.", nombre_comercial="CrediDiario",
                       direccion="Huancayo, Junín"))  # fmt: skip
    for clave, (valor, desc) in DEFAULT_PARAMS.items():
        if db.get(Parametro, clave) is None:
            db.add(Parametro(clave=clave, valor=valor, descripcion=desc))
    if not db.scalar(select(PlanCredito.id).limit(1)):
        for freq, plazos in (
            (Frecuencia.DIARIO, DIARIO_PLAZOS),
            (Frecuencia.SEMANAL, SEMANAL_PLAZOS),
            (Frecuencia.QUINCENAL, QUINCENAL_PLAZOS),
        ):
            for n in plazos:
                db.add(PlanCredito(frecuencia=freq, n_cuotas=n, tasa_total=tasa_para(n, freq)))
    if not db.scalar(select(TramoMora.id).limit(1)):
        db.add(TramoMora(dias_desde=1, dias_hasta=None, monto_dia=Decimal("0.50")))
    if not db.scalar(select(Denominacion.valor).limit(1)):
        for v, t in DENOMINACIONES:
            db.add(Denominacion(valor=Decimal(v), tipo=t))
    if not db.scalar(select(Feriado.fecha).limit(1)):
        for f, d in FERIADOS_2026:
            db.add(Feriado(fecha=date.fromisoformat(f), descripcion=d))
    if not db.scalar(select(SerieComprobante.id).limit(1)):
        db.add(SerieComprobante(tipo="RECIBO_PAGO", serie="R001"))
        db.add(SerieComprobante(tipo="DESEMBOLSO", serie="D001"))
    if not db.scalar(select(CategoriaGasto.id).limit(1)):
        for n in ("Movilidad", "Útiles de oficina", "Servicios", "Alquiler", "Planilla", "Otros"):
            db.add(CategoriaGasto(nombre=n))
    if not db.scalar(select(Usuario.id).where(Usuario.rol == Rol.ADMIN).limit(1)):
        db.add(
            Usuario(
                username=settings.FIRST_ADMIN_USERNAME,
                nombre="Administrador",
                password_hash=hash_password(settings.FIRST_ADMIN_PASSWORD),
                rol=Rol.ADMIN,
            )
        )
    db.commit()
