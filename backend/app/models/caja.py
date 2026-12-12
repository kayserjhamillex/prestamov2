import enum
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, Enum, ForeignKey, Integer, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import Money
from app.models.credito import MedioPago
from app.models.usuario import Usuario


class TipoCaja(enum.StrEnum):
    OFICINA = "OFICINA"
    COBRADOR = "COBRADOR"


class EstadoSesion(enum.StrEnum):
    ABIERTA = "ABIERTA"
    CERRADA = "CERRADA"


class TipoMovimiento(enum.StrEnum):
    INGRESO = "INGRESO"
    EGRESO = "EGRESO"


class ConceptoMovimiento(enum.StrEnum):
    PAGO = "PAGO"
    DESEMBOLSO = "DESEMBOLSO"
    GASTO = "GASTO"
    TRANSFERENCIA = "TRANSFERENCIA"
    ANULACION = "ANULACION"
    AJUSTE = "AJUSTE"


class Caja(Base):
    __tablename__ = "cajas"

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(80))
    tipo: Mapped[TipoCaja] = mapped_column(Enum(TipoCaja, name="tipo_caja"))
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), unique=True)
    activo: Mapped[bool] = mapped_column(Boolean, default=True)

    usuario: Mapped[Usuario] = relationship(lazy="joined")


class CajaSesion(Base):
    __tablename__ = "caja_sesiones"

    id: Mapped[int] = mapped_column(primary_key=True)
    caja_id: Mapped[int] = mapped_column(ForeignKey("cajas.id"), index=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    fecha: Mapped[date] = mapped_column(Date, index=True)
    apertura_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    monto_inicial: Mapped[Money]
    cierre_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    estado: Mapped[EstadoSesion] = mapped_column(
        Enum(EstadoSesion, name="estado_sesion"), default=EstadoSesion.ABIERTA, index=True
    )
    # Cierre (se congelan al cerrar)
    esperado_efectivo: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    esperado_yape: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    esperado_plin: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    esperado_transferencia: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    contado_efectivo: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    contado_yape: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    contado_plin: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    contado_transferencia: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    diferencia: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))  # + sobrante / − faltante
    observacion: Mapped[str | None] = mapped_column(String(500))
    cerrado_por: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))

    caja: Mapped[Caja] = relationship(lazy="joined")
    usuario: Mapped[Usuario] = relationship(foreign_keys=[usuario_id], lazy="joined")
    arqueo: Mapped[list["ArqueoDetalle"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin", order_by="ArqueoDetalle.denominacion.desc()"
    )


class CajaMovimiento(Base):
    __tablename__ = "caja_movimientos"

    id: Mapped[int] = mapped_column(primary_key=True)
    # NULL = pendiente: se incorpora a la próxima sesión que abra el usuario.
    sesion_id: Mapped[int | None] = mapped_column(ForeignKey("caja_sesiones.id"), index=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    fecha: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    tipo: Mapped[TipoMovimiento] = mapped_column(Enum(TipoMovimiento, name="tipo_movimiento"))
    concepto: Mapped[ConceptoMovimiento] = mapped_column(Enum(ConceptoMovimiento, name="concepto_movimiento"))
    medio: Mapped[MedioPago] = mapped_column(Enum(MedioPago, name="medio_pago"))
    monto: Mapped[Money]
    categoria_id: Mapped[int | None] = mapped_column(ForeignKey("categorias_gasto.id"))
    pago_id: Mapped[int | None] = mapped_column(ForeignKey("pagos.id"), index=True)
    credito_id: Mapped[int | None] = mapped_column(ForeignKey("creditos.id"), index=True)
    sesion_contraparte_id: Mapped[int | None] = mapped_column(ForeignKey("caja_sesiones.id"))
    glosa: Mapped[str] = mapped_column(String(250), default="")


class ArqueoDetalle(Base):
    __tablename__ = "arqueo_detalle"

    id: Mapped[int] = mapped_column(primary_key=True)
    sesion_id: Mapped[int] = mapped_column(ForeignKey("caja_sesiones.id", ondelete="CASCADE"), index=True)
    denominacion: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    cantidad: Mapped[int] = mapped_column(Integer)
    subtotal: Mapped[Money]


class ResultadoVisita(enum.StrEnum):
    PAGO = "PAGO"
    PARCIAL = "PARCIAL"
    NO_PAGO = "NO_PAGO"


class MotivoNoPago(enum.StrEnum):
    NO_ESTABA = "NO_ESTABA"
    SIN_DINERO = "SIN_DINERO"
    PROMESA = "PROMESA"
    OTRO = "OTRO"


class Visita(Base):
    __tablename__ = "visitas"

    id: Mapped[int] = mapped_column(primary_key=True)
    credito_id: Mapped[int] = mapped_column(ForeignKey("creditos.id"), index=True)
    cobrador_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    fecha: Mapped[date] = mapped_column(Date, index=True)
    registrado_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    resultado: Mapped[ResultadoVisita] = mapped_column(Enum(ResultadoVisita, name="resultado_visita"))
    motivo: Mapped[MotivoNoPago | None] = mapped_column(Enum(MotivoNoPago, name="motivo_no_pago"))
    fecha_promesa: Mapped[date | None] = mapped_column(Date, index=True)
    monto_promesa: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    promesa_cumplida: Mapped[bool | None] = mapped_column(Boolean)
    pago_id: Mapped[int | None] = mapped_column(ForeignKey("pagos.id"))
    monto_esperado: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    lat: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    lng: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    observacion: Mapped[str | None] = mapped_column(String(250))
    idempotency_key: Mapped[str | None] = mapped_column(String(64), unique=True)


class Notificacion(Base):
    """Recordatorios enviados o abiertos (link wa.me / webhook). Evita repetir y deja rastro."""

    __tablename__ = "notificaciones"

    id: Mapped[int] = mapped_column(primary_key=True)
    credito_id: Mapped[int] = mapped_column(ForeignKey("creditos.id"), index=True)
    tipo: Mapped[str] = mapped_column(String(20))  # VENCE_HOY | ATRASO | RENOVACION
    canal: Mapped[str] = mapped_column(String(20))  # WHATSAPP_LINK | WEBHOOK
    estado: Mapped[str] = mapped_column(String(20))  # ABIERTO | ENVIADO | ERROR
    telefono: Mapped[str | None] = mapped_column(String(15))
    mensaje: Mapped[str] = mapped_column(String(1000))
    detalle: Mapped[str | None] = mapped_column(String(500))
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    fecha: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
