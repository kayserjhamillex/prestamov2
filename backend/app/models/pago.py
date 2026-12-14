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
    LargeBinary,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import Money
from app.models.credito import Credito, Cuota, MedioPago
from app.models.usuario import Usuario


class TipoPago(enum.StrEnum):
    NORMAL = "NORMAL"
    CANCELACION_TOTAL = "CANCELACION_TOTAL"


class Pago(Base):
    __tablename__ = "pagos"
    __table_args__ = (UniqueConstraint("serie", "numero"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    serie: Mapped[str] = mapped_column(String(10))
    numero: Mapped[int] = mapped_column(Integer)
    credito_id: Mapped[int] = mapped_column(ForeignKey("creditos.id"), index=True)
    tipo: Mapped[TipoPago] = mapped_column(Enum(TipoPago, name="tipo_pago"), default=TipoPago.NORMAL)
    fecha_hora: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    fecha_corte: Mapped[date] = mapped_column(Date, index=True)  # fecha usada para calcular la mora
    monto: Mapped[Money]
    medio: Mapped[MedioPago] = mapped_column(Enum(MedioPago, name="medio_pago"))
    num_operacion: Mapped[str | None] = mapped_column(String(40))
    aplicado_mora: Mapped[Money]
    aplicado_interes: Mapped[Money]
    aplicado_capital: Mapped[Money]
    descuento: Mapped[Money] = mapped_column(default=Decimal("0"))
    saldo_anterior: Mapped[Money]
    saldo_nuevo: Mapped[Money]
    cuotas_restantes: Mapped[int] = mapped_column(Integer)
    cobrador_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    caja_sesion_id: Mapped[int | None] = mapped_column(ForeignKey("caja_sesiones.id"), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(64), unique=True)
    token_publico: Mapped[str] = mapped_column(String(32), unique=True, default=lambda: uuid.uuid4().hex)
    lat: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    lng: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    observacion: Mapped[str | None] = mapped_column(String(250))
    evidencia_tipo: Mapped[str | None] = mapped_column(String(20))
    evidencia_imagen: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    anulado: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    anulado_por: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    anulado_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    motivo_anulacion: Mapped[str | None] = mapped_column(String(250))

    credito: Mapped[Credito] = relationship(lazy="joined")
    cobrador: Mapped[Usuario] = relationship(foreign_keys=[cobrador_id], lazy="joined")
    detalle: Mapped[list["PagoDetalle"]] = relationship(
        back_populates="pago", cascade="all, delete-orphan", lazy="selectin", order_by="PagoDetalle.numero"
    )

    @property
    def tiene_evidencia(self) -> bool:
        return self.evidencia_tipo is not None

    @property
    def comprobante(self) -> str:
        return f"{self.serie}-{self.numero:08d}"


class PagoDetalle(Base):
    __tablename__ = "pago_detalle"

    id: Mapped[int] = mapped_column(primary_key=True)
    pago_id: Mapped[int] = mapped_column(ForeignKey("pagos.id", ondelete="CASCADE"), index=True)
    cuota_id: Mapped[int] = mapped_column(ForeignKey("cuotas.id"), index=True)
    numero: Mapped[int] = mapped_column(Integer)
    mora: Mapped[Money]
    interes: Mapped[Money]
    capital: Mapped[Money]
    descuento: Mapped[Money] = mapped_column(default=Decimal("0"))
    completo_cuota: Mapped[bool] = mapped_column(Boolean, default=False)

    pago: Mapped[Pago] = relationship(back_populates="detalle")
    cuota: Mapped[Cuota] = relationship(lazy="joined")


class Condonacion(Base):
    __tablename__ = "condonaciones"

    id: Mapped[int] = mapped_column(primary_key=True)
    credito_id: Mapped[int] = mapped_column(ForeignKey("creditos.id"), index=True)
    cuota_id: Mapped[int] = mapped_column(ForeignKey("cuotas.id"))
    monto: Mapped[Money]
    motivo: Mapped[str] = mapped_column(String(250))
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    fecha: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
