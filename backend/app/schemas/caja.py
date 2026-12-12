from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.models import (
    ConceptoMovimiento,
    EstadoSesion,
    MedioPago,
    MotivoNoPago,
    ResultadoVisita,
    TipoMovimiento,
)
from app.schemas.common import ORMModel


class AperturaIn(BaseModel):
    monto_inicial: Decimal = Field(ge=0, le=1_000_000, decimal_places=2)


class MovimientoIn(BaseModel):
    tipo: TipoMovimiento = TipoMovimiento.EGRESO
    concepto: ConceptoMovimiento = ConceptoMovimiento.GASTO
    medio: MedioPago = MedioPago.EFECTIVO
    monto: Decimal = Field(gt=0, le=1_000_000, decimal_places=2)
    categoria_id: int | None = None
    glosa: str = Field(min_length=3, max_length=250)


class TransferenciaIn(BaseModel):
    sesion_destino_id: int
    monto: Decimal = Field(gt=0, le=1_000_000, decimal_places=2)
    glosa: str = Field(default="", max_length=200)


class ConteoItem(BaseModel):
    valor: Decimal
    cantidad: int = Field(ge=0, le=100_000)


class CierreIn(BaseModel):
    denominaciones: list[ConteoItem]
    contado_yape: Decimal = Field(default=Decimal("0"), ge=0, decimal_places=2)
    contado_plin: Decimal = Field(default=Decimal("0"), ge=0, decimal_places=2)
    contado_transferencia: Decimal = Field(default=Decimal("0"), ge=0, decimal_places=2)
    observacion: str | None = Field(default=None, max_length=500)


class UsuarioMini(ORMModel):
    id: int
    nombre: str


class CajaMini(ORMModel):
    id: int
    nombre: str
    tipo: str


class MovimientoOut(ORMModel):
    id: int
    fecha: datetime
    tipo: TipoMovimiento
    concepto: ConceptoMovimiento
    medio: MedioPago
    monto: Decimal
    glosa: str
    pago_id: int | None
    credito_id: int | None
    categoria_id: int | None


class ArqueoOut(ORMModel):
    denominacion: Decimal
    cantidad: int
    subtotal: Decimal


class SesionOut(ORMModel):
    id: int
    caja: CajaMini
    usuario: UsuarioMini
    fecha: date
    apertura_at: datetime
    cierre_at: datetime | None
    estado: EstadoSesion
    monto_inicial: Decimal
    esperado_efectivo: Decimal | None
    esperado_yape: Decimal | None
    esperado_plin: Decimal | None
    esperado_transferencia: Decimal | None
    contado_efectivo: Decimal | None
    contado_yape: Decimal | None
    contado_plin: Decimal | None
    contado_transferencia: Decimal | None
    diferencia: Decimal | None
    observacion: str | None


class ResumenOut(BaseModel):
    esperado: dict[str, Decimal]
    esperado_digital: Decimal
    ingresos: Decimal
    egresos: Decimal
    por_concepto: dict[str, Decimal]


class SesionDetalleOut(SesionOut):
    resumen: ResumenOut
    movimientos: list[MovimientoOut] = []
    arqueo: list[ArqueoOut] = []


class CajaActualOut(BaseModel):
    sesion: SesionDetalleOut | None
    pendientes: int
    pendientes_monto: Decimal


# ---------------- ruta
class RutaItem(BaseModel):
    credito_id: int
    codigo: str | None
    cliente_id: int
    cliente: str
    celular: str | None
    direccion: str | None
    referencia: str | None
    negocio: str | None
    zona: str | None
    lat: Decimal | None
    lng: Decimal | None
    cuota: Decimal
    saldo: Decimal
    vencido: Decimal
    mora: Decimal
    a_cobrar: Decimal
    cuotas_vencidas: int
    dias_atraso: int
    estado: str
    frecuencia: str
    visita_hoy: ResultadoVisita | None = None
    promesa_hoy: bool = False


class VisitaIn(BaseModel):
    credito_id: int
    motivo: MotivoNoPago
    fecha: date | None = None
    fecha_promesa: date | None = None
    monto_promesa: Decimal | None = Field(default=None, gt=0, decimal_places=2)
    observacion: str | None = Field(default=None, max_length=250)
    lat: Decimal | None = Field(default=None, ge=-90, le=90)
    lng: Decimal | None = Field(default=None, ge=-180, le=180)
    idempotency_key: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class VisitaOut(ORMModel):
    id: int
    credito_id: int
    fecha: date
    resultado: ResultadoVisita
    motivo: MotivoNoPago | None
    fecha_promesa: date | None
    monto_promesa: Decimal | None
    promesa_cumplida: bool | None
    observacion: str | None
