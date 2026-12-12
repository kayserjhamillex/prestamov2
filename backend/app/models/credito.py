import enum
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.domain.finance import EstadoCredito
from app.models.base import Money, TimestampMixin
from app.models.cliente import Cliente
from app.models.configuracion import Frecuencia
from app.models.usuario import Usuario


class MedioPago(enum.StrEnum):
    EFECTIVO = "EFECTIVO"
    YAPE = "YAPE"
    PLIN = "PLIN"
    TRANSFERENCIA = "TRANSFERENCIA"


class EstadoCuota(enum.StrEnum):
    PENDIENTE = "PENDIENTE"
    PARCIAL = "PARCIAL"
    PAGADA = "PAGADA"


class TipoKardex(enum.StrEnum):
    DESEMBOLSO = "DESEMBOLSO"
    PAGO = "PAGO"
    ANULACION = "ANULACION"
    CONDONACION = "CONDONACION"
    DESCUENTO = "DESCUENTO"
    REFINANCIACION = "REFINANCIACION"
    CASTIGO = "CASTIGO"
    MIGRACION = "MIGRACION"


class Credito(TimestampMixin, Base):
    __tablename__ = "creditos"

    id: Mapped[int] = mapped_column(primary_key=True)
    codigo: Mapped[str | None] = mapped_column(String(20), unique=True, index=True)
    token_publico: Mapped[str] = mapped_column(String(32), unique=True, default=lambda: uuid.uuid4().hex)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id"), index=True)
    cobrador_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)
    frecuencia: Mapped[Frecuencia] = mapped_column(Enum(Frecuencia, name="frecuencia"))
    n_cuotas: Mapped[int] = mapped_column(Integer)
    capital: Mapped[Money]
    tasa_total: Mapped[Decimal] = mapped_column(Numeric(9, 6))
    interes_total: Mapped[Money]
    total_pagar: Mapped[Money]
    cuota: Mapped[Money]
    fecha_desembolso: Mapped[date] = mapped_column(Date, index=True)
    fecha_primera_cuota: Mapped[date] = mapped_column(Date)
    fecha_fin: Mapped[date] = mapped_column(Date, index=True)
    tem: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    tea: Mapped[Decimal | None] = mapped_column(Numeric(14, 6))
    tcea: Mapped[Decimal | None] = mapped_column(Numeric(14, 6))
    estado: Mapped[EstadoCredito] = mapped_column(
        Enum(EstadoCredito, name="estado_credito"), default=EstadoCredito.VIGENTE, index=True
    )
    dias_atraso: Mapped[int] = mapped_column(Integer, default=0)
    credito_origen_id: Mapped[int | None] = mapped_column(ForeignKey("creditos.id"))
    saldo_refinanciado: Mapped[Money] = mapped_column(default=Decimal("0"))
    monto_entregado: Mapped[Money]
    medio_desembolso: Mapped[MedioPago] = mapped_column(Enum(MedioPago, name="medio_pago"))
    num_operacion_desembolso: Mapped[str | None] = mapped_column(String(40))
    es_migrado: Mapped[bool] = mapped_column(Boolean, default=False)
    observaciones: Mapped[str | None] = mapped_column(String(500))
    creado_por: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    cerrado_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    cliente: Mapped[Cliente] = relationship(lazy="joined")
    cobrador: Mapped[Usuario | None] = relationship(foreign_keys=[cobrador_id], lazy="joined")
    cuotas: Mapped[list["Cuota"]] = relationship(
        back_populates="credito", order_by="Cuota.numero", cascade="all, delete-orphan", lazy="selectin"
    )
    credito_origen: Mapped["Credito | None"] = relationship(remote_side=[id], lazy="select")

    @property
    def saldo_capital(self) -> Decimal:
        return sum((c.capital - c.capital_pagado for c in self.cuotas), Decimal("0"))

    @property
    def saldo_interes(self) -> Decimal:
        return sum((c.interes - c.interes_pagado - c.interes_descontado for c in self.cuotas), Decimal("0"))

    @property
    def saldo(self) -> Decimal:
        return self.saldo_capital + self.saldo_interes

    @property
    def cuotas_pagadas(self) -> int:
        return sum(1 for c in self.cuotas if c.estado == EstadoCuota.PAGADA)


class Cuota(Base):
    __tablename__ = "cuotas"
    __table_args__ = (UniqueConstraint("credito_id", "numero"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    credito_id: Mapped[int] = mapped_column(ForeignKey("creditos.id", ondelete="CASCADE"), index=True)
    numero: Mapped[int] = mapped_column(Integer)
    fecha_vencimiento: Mapped[date] = mapped_column(Date, index=True)
    capital: Mapped[Money]
    interes: Mapped[Money]
    capital_pagado: Mapped[Money] = mapped_column(default=Decimal("0"))
    interes_pagado: Mapped[Money] = mapped_column(default=Decimal("0"))
    interes_descontado: Mapped[Money] = mapped_column(default=Decimal("0"))
    mora_pagada: Mapped[Money] = mapped_column(default=Decimal("0"))
    mora_condonada: Mapped[Money] = mapped_column(default=Decimal("0"))
    estado: Mapped[EstadoCuota] = mapped_column(
        Enum(EstadoCuota, name="estado_cuota"), default=EstadoCuota.PENDIENTE, index=True
    )
    fecha_pago: Mapped[date | None] = mapped_column(Date)

    credito: Mapped[Credito] = relationship(back_populates="cuotas")

    @property
    def monto(self) -> Decimal:
        return self.capital + self.interes

    @property
    def saldo(self) -> Decimal:
        return (
            self.capital + self.interes - self.capital_pagado - self.interes_pagado - self.interes_descontado
        )


class Kardex(Base):
    __tablename__ = "kardex"

    id: Mapped[int] = mapped_column(primary_key=True)
    credito_id: Mapped[int] = mapped_column(ForeignKey("creditos.id", ondelete="CASCADE"), index=True)
    fecha: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    tipo: Mapped[TipoKardex] = mapped_column(Enum(TipoKardex, name="tipo_kardex"))
    cargo: Mapped[Money] = mapped_column(default=Decimal("0"))  # aumenta la deuda
    abono: Mapped[Money] = mapped_column(default=Decimal("0"))  # disminuye la deuda
    saldo: Mapped[Money]
    pago_id: Mapped[int | None] = mapped_column(Integer)  # FK a pagos (Fase 3)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    glosa: Mapped[str] = mapped_column(String(250), default="")
