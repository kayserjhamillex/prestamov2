from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field, model_validator

from app.models import MedioPago, TipoPago
from app.schemas.common import ORMModel


class PagoBase(BaseModel):
    credito_id: int
    monto: Decimal | None = Field(default=None, gt=0, le=1_000_000, decimal_places=2)
    cancelacion_total: bool = Field(default=False, description="Paga la liquidación total con descuento")
    fecha: date | None = Field(default=None, description="Fecha del cobro (solo pagos offline o ADMIN)")

    @model_validator(mode="after")
    def _monto(self) -> "PagoBase":
        if not self.cancelacion_total and self.monto is None:
            raise ValueError("Ingrese el monto")
        return self


class PagoPreviewIn(PagoBase):
    pass


class PagoCreate(PagoBase):
    medio: MedioPago = MedioPago.EFECTIVO
    num_operacion: str | None = Field(default=None, max_length=40)
    idempotency_key: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    lat: Decimal | None = Field(default=None, ge=-90, le=90)
    lng: Decimal | None = Field(default=None, ge=-180, le=180)
    observacion: str | None = Field(default=None, max_length=250)
    evidencia_base64: str | None = Field(default=None, repr=False, description="Imagen JPG, PNG o WEBP en base64")
    registrar_visita: bool = Field(default=False, description="Cobro desde la ruta: registra la visita")

    @model_validator(mode="after")
    def _operacion(self) -> "PagoCreate":
        if self.medio == MedioPago.TRANSFERENCIA and not (self.num_operacion or "").strip():
            raise ValueError("El número de operación es obligatorio para transferencias")
        return self


class DistribucionCuota(BaseModel):
    numero: int
    mora: Decimal
    interes: Decimal
    capital: Decimal
    descuento: Decimal = Decimal("0")
    completo_cuota: bool


class PagoPreviewOut(BaseModel):
    fecha: date
    monto: Decimal
    mora: Decimal
    interes: Decimal
    capital: Decimal
    descuento: Decimal
    saldo_anterior: Decimal
    saldo_nuevo: Decimal
    deuda_total: Decimal
    cuotas_restantes: int
    detalle: list[DistribucionCuota]


class UsuarioMini(ORMModel):
    id: int
    nombre: str


class CreditoMini(ORMModel):
    id: int
    codigo: str | None
    cliente_id: int


class PagoDetalleOut(ORMModel):
    numero: int
    mora: Decimal
    interes: Decimal
    capital: Decimal
    descuento: Decimal
    completo_cuota: bool


class PagoOut(ORMModel):
    id: int
    comprobante: str
    credito: CreditoMini
    cliente_nombre: str = ""
    cliente_celular: str | None = None
    tipo: TipoPago
    fecha_hora: datetime
    fecha_corte: date
    monto: Decimal
    medio: MedioPago
    num_operacion: str | None
    aplicado_mora: Decimal
    aplicado_interes: Decimal
    aplicado_capital: Decimal
    descuento: Decimal
    saldo_anterior: Decimal
    saldo_nuevo: Decimal
    cuotas_restantes: int
    cobrador: UsuarioMini
    token_publico: str
    observacion: str | None
    anulado: bool
    anulado_at: datetime | None
    motivo_anulacion: str | None
    detalle: list[PagoDetalleOut] = []
    whatsapp_url: str | None = None
    comprobante_url: str = ""
    tiene_evidencia: bool = False


class AnulacionIn(BaseModel):
    motivo: str = Field(min_length=5, max_length=250)


class CondonacionIn(BaseModel):
    monto: Decimal | None = Field(default=None, gt=0, decimal_places=2, description="Vacío = toda la mora")
    motivo: str = Field(min_length=5, max_length=250)


class CondonacionOut(BaseModel):
    monto: Decimal
    cuotas: list[int]
