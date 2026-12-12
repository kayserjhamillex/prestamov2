from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field, model_validator

from app.domain.finance import EstadoCredito
from app.models import EstadoCuota, Frecuencia, MedioPago, TipoKardex
from app.schemas.common import ORMModel


class SimulacionIn(BaseModel):
    monto: Decimal = Field(gt=0, le=1_000_000, decimal_places=2)
    n_cuotas: int = Field(ge=1, le=400)
    frecuencia: Frecuencia = Frecuencia.DIARIO
    fecha_desembolso: date | None = None
    fecha_primera_cuota: date | None = None
    tasa_total: Decimal | None = Field(
        default=None, ge=0, le=10, description="Solo ADMIN: tasa distinta a la del plan"
    )


class CuotaSimulada(BaseModel):
    numero: int
    fecha: date
    capital: Decimal
    interes: Decimal
    cuota: Decimal
    saldo: Decimal


class SimulacionOut(BaseModel):
    monto: Decimal
    n_cuotas: int
    frecuencia: Frecuencia
    tasa_total: Decimal
    interes_total: Decimal
    total_pagar: Decimal
    cuota: Decimal
    capital_cuota: Decimal
    interes_cuota: Decimal
    ultima_cuota: Decimal
    fecha_desembolso: date
    fecha_primera_cuota: date
    fecha_fin: date
    tem: Decimal
    tea: Decimal
    tcea: Decimal
    tope_tea: Decimal
    supera_tope_tea: bool
    cronograma: list[CuotaSimulada]


class CreditoCreate(SimulacionIn):
    cliente_id: int
    cobrador_id: int | None = None
    medio_desembolso: MedioPago = MedioPago.EFECTIVO
    num_operacion_desembolso: str | None = Field(default=None, max_length=40)
    credito_origen_id: int | None = Field(default=None, description="Crédito que se renueva/refinancia")
    observaciones: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _operacion(self) -> "CreditoCreate":
        if self.medio_desembolso != MedioPago.EFECTIVO and not (self.num_operacion_desembolso or "").strip():
            raise ValueError("Ingrese el número de operación del desembolso")
        return self


class ClienteMini(ORMModel):
    id: int
    dni: str | None
    nombre_completo: str
    celular: str | None
    direccion: str | None
    negocio: str | None


class UsuarioMini(ORMModel):
    id: int
    nombre: str


class CuotaOut(ORMModel):
    id: int
    numero: int
    fecha_vencimiento: date
    capital: Decimal
    interes: Decimal
    monto: Decimal
    capital_pagado: Decimal
    interes_pagado: Decimal
    interes_descontado: Decimal
    mora_pagada: Decimal
    mora_condonada: Decimal
    saldo: Decimal
    estado: EstadoCuota
    fecha_pago: date | None
    dias_atraso: int = 0
    mora_pendiente: Decimal = Decimal("0")


class CreditoListItem(ORMModel):
    id: int
    codigo: str | None
    cliente: ClienteMini
    cobrador: UsuarioMini | None
    frecuencia: Frecuencia
    n_cuotas: int
    capital: Decimal
    cuota: Decimal
    total_pagar: Decimal
    saldo: Decimal
    cuotas_pagadas: int
    fecha_desembolso: date
    fecha_fin: date
    estado: EstadoCredito
    dias_atraso: int
    es_migrado: bool


class CreditoOut(CreditoListItem):
    tasa_total: Decimal
    interes_total: Decimal
    saldo_capital: Decimal
    saldo_interes: Decimal
    fecha_primera_cuota: date
    tem: Decimal | None
    tea: Decimal | None
    tcea: Decimal | None
    credito_origen_id: int | None
    saldo_refinanciado: Decimal
    monto_entregado: Decimal
    medio_desembolso: MedioPago
    num_operacion_desembolso: str | None
    observaciones: str | None
    token_publico: str
    created_at: datetime
    cuotas: list[CuotaOut] = []
    mora_pendiente: Decimal = Decimal("0")
    supera_tope_tea: bool = False


class LiquidacionOut(BaseModel):
    fecha: date
    mora: Decimal
    capital: Decimal
    interes: Decimal
    descuento: Decimal
    total: Decimal
    deuda_sin_descuento: Decimal


class KardexOut(ORMModel):
    id: int
    fecha: datetime
    tipo: TipoKardex
    cargo: Decimal
    abono: Decimal
    saldo: Decimal
    pago_id: int | None
    glosa: str


class MotivoIn(BaseModel):
    motivo: str = Field(min_length=3, max_length=250)
