import enum
from decimal import Decimal

from sqlalchemy import Boolean, Enum, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin
from app.models.configuracion import Zona
from app.models.usuario import Usuario


class Calificacion(enum.StrEnum):
    NORMAL = "NORMAL"
    CPP = "CPP"
    DEFICIENTE = "DEFICIENTE"
    DUDOSO = "DUDOSO"
    PERDIDA = "PERDIDA"


class Cliente(TimestampMixin, Base):
    __tablename__ = "clientes"

    id: Mapped[int] = mapped_column(primary_key=True)
    # DNI nullable: clientes migrados desde Excel no lo tienen.
    dni: Mapped[str | None] = mapped_column(String(8), unique=True, index=True)
    nombres: Mapped[str] = mapped_column(String(120))
    apellidos: Mapped[str] = mapped_column(String(120), index=True)
    celular: Mapped[str | None] = mapped_column(String(15))
    celular2: Mapped[str | None] = mapped_column(String(15))
    direccion: Mapped[str | None] = mapped_column(String(250))
    referencia: Mapped[str | None] = mapped_column(String(250))
    negocio: Mapped[str | None] = mapped_column(String(150))
    zona_id: Mapped[int | None] = mapped_column(ForeignKey("zonas.id"), index=True)
    cobrador_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)
    lat: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    lng: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    foto_dni: Mapped[str | None] = mapped_column(String(250))
    foto_negocio: Mapped[str | None] = mapped_column(String(250))
    calificacion: Mapped[Calificacion] = mapped_column(
        Enum(Calificacion, name="calificacion"), default=Calificacion.NORMAL
    )
    lista_negra: Mapped[bool] = mapped_column(Boolean, default=False)
    motivo_lista_negra: Mapped[str | None] = mapped_column(String(250))
    observaciones: Mapped[str | None] = mapped_column(Text)
    activo: Mapped[bool] = mapped_column(Boolean, default=True)

    zona: Mapped[Zona | None] = relationship(lazy="joined")
    cobrador: Mapped[Usuario | None] = relationship(lazy="joined")
    aval: Mapped["Aval | None"] = relationship(
        back_populates="cliente", uselist=False, cascade="all, delete-orphan", lazy="selectin"
    )

    @property
    def nombre_completo(self) -> str:
        return f"{self.apellidos} {self.nombres}".strip()


class Aval(Base):
    __tablename__ = "avales"

    id: Mapped[int] = mapped_column(primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id", ondelete="CASCADE"), unique=True)
    dni: Mapped[str | None] = mapped_column(String(8))
    nombres: Mapped[str] = mapped_column(String(200))
    celular: Mapped[str | None] = mapped_column(String(15))
    direccion: Mapped[str | None] = mapped_column(String(250))
    parentesco: Mapped[str | None] = mapped_column(String(50))

    cliente: Mapped[Cliente] = relationship(back_populates="aval")
