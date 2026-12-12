from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import JsonType


class Importacion(Base):
    """Registro de cada migración desde Excel (quién, cuándo, qué archivo y qué se creó)."""

    __tablename__ = "importaciones"

    id: Mapped[int] = mapped_column(primary_key=True)
    archivo: Mapped[str] = mapped_column(String(200))
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    fecha: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    filas_archivo: Mapped[int] = mapped_column(Integer)
    filas_importadas: Mapped[int] = mapped_column(Integer)
    resumen: Mapped[dict] = mapped_column(JsonType)
