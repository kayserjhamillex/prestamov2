import enum
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, Date, Enum, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import JsonType, Money, TimestampMixin


class Frecuencia(enum.StrEnum):
    DIARIO = "DIARIO"
    SEMANAL = "SEMANAL"
    QUINCENAL = "QUINCENAL"


class Empresa(TimestampMixin, Base):
    __tablename__ = "empresa"

    id: Mapped[int] = mapped_column(primary_key=True)
    ruc: Mapped[str] = mapped_column(String(11), default="")
    razon_social: Mapped[str] = mapped_column(String(200), default="")
    nombre_comercial: Mapped[str] = mapped_column(String(200), default="")
    direccion: Mapped[str] = mapped_column(String(250), default="")
    telefono: Mapped[str] = mapped_column(String(30), default="")
    logo_path: Mapped[str | None] = mapped_column(String(250))
    texto_contrato: Mapped[str | None] = mapped_column(Text)


class Parametro(TimestampMixin, Base):
    __tablename__ = "parametros"

    clave: Mapped[str] = mapped_column(String(60), primary_key=True)
    valor: Mapped[Any] = mapped_column(JsonType)
    descripcion: Mapped[str] = mapped_column(String(250), default="")


class PlanCredito(Base):
    """Plazos ofrecidos. tasa_total = interés total del crédito (0.10 = 10 %)."""

    __tablename__ = "planes_credito"
    __table_args__ = (UniqueConstraint("frecuencia", "n_cuotas"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    frecuencia: Mapped[Frecuencia] = mapped_column(Enum(Frecuencia, name="frecuencia"))
    n_cuotas: Mapped[int] = mapped_column(Integer)
    tasa_total: Mapped[Decimal] = mapped_column(Numeric(9, 6))
    activo: Mapped[bool] = mapped_column(Boolean, default=True)


class TramoMora(Base):
    __tablename__ = "tramos_mora"

    id: Mapped[int] = mapped_column(primary_key=True)
    dias_desde: Mapped[int] = mapped_column(Integer)
    dias_hasta: Mapped[int | None] = mapped_column(Integer)  # None = sin tope
    monto_dia: Mapped[Money]


class Feriado(Base):
    __tablename__ = "feriados"

    fecha: Mapped[date] = mapped_column(Date, primary_key=True)
    descripcion: Mapped[str] = mapped_column(String(120))


class Zona(TimestampMixin, Base):
    __tablename__ = "zonas"

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(80), unique=True)
    descripcion: Mapped[str | None] = mapped_column(String(250))
    activo: Mapped[bool] = mapped_column(Boolean, default=True)


class SerieComprobante(Base):
    __tablename__ = "series_comprobante"

    id: Mapped[int] = mapped_column(primary_key=True)
    tipo: Mapped[str] = mapped_column(String(30))  # RECIBO_PAGO, DESEMBOLSO…
    serie: Mapped[str] = mapped_column(String(10), unique=True)
    correlativo: Mapped[int] = mapped_column(Integer, default=0)
    activo: Mapped[bool] = mapped_column(Boolean, default=True)


class Denominacion(Base):
    __tablename__ = "denominaciones"

    valor: Mapped[Decimal] = mapped_column(Numeric(8, 2), primary_key=True, autoincrement=False)
    tipo: Mapped[str] = mapped_column(String(10))  # BILLETE | MONEDA
    activo: Mapped[bool] = mapped_column(Boolean, default=True)


class CategoriaGasto(Base):
    __tablename__ = "categorias_gasto"

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(80), unique=True)
    activo: Mapped[bool] = mapped_column(Boolean, default=True)
