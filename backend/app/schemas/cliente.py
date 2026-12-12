from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

from app.models import Calificacion
from app.schemas.common import ORMModel

DNI_PATTERN = r"^\d{8}$"
CEL_PATTERN = r"^9\d{8}$"


def _upper(v: str | None) -> str | None:
    return " ".join(v.split()).upper() if v else v


class AvalIn(BaseModel):
    dni: str | None = Field(default=None, pattern=DNI_PATTERN)
    nombres: str = Field(min_length=2, max_length=200)
    celular: str | None = Field(default=None, pattern=CEL_PATTERN)
    direccion: str | None = Field(default=None, max_length=250)
    parentesco: str | None = Field(default=None, max_length=50)

    _u = field_validator("nombres")(_upper)


class AvalOut(AvalIn, ORMModel):
    id: int


class ClienteBase(BaseModel):
    nombres: str = Field(min_length=2, max_length=120)
    apellidos: str = Field(min_length=2, max_length=120)
    celular: str | None = Field(default=None, pattern=CEL_PATTERN)
    celular2: str | None = Field(default=None, pattern=CEL_PATTERN)
    direccion: str | None = Field(default=None, max_length=250)
    referencia: str | None = Field(default=None, max_length=250)
    negocio: str | None = Field(default=None, max_length=150)
    zona_id: int | None = None
    cobrador_id: int | None = None
    lat: Decimal | None = Field(default=None, ge=-90, le=90)
    lng: Decimal | None = Field(default=None, ge=-180, le=180)
    observaciones: str | None = None

    _u = field_validator("nombres", "apellidos")(_upper)


class ClienteCreate(ClienteBase):
    dni: str = Field(pattern=DNI_PATTERN, description="DNI de 8 dígitos")
    aval: AvalIn | None = None


class ClienteUpdate(BaseModel):
    dni: str | None = Field(default=None, pattern=DNI_PATTERN)
    nombres: str | None = Field(default=None, min_length=2, max_length=120)
    apellidos: str | None = Field(default=None, min_length=2, max_length=120)
    celular: str | None = Field(default=None, pattern=CEL_PATTERN)
    celular2: str | None = Field(default=None, pattern=CEL_PATTERN)
    direccion: str | None = Field(default=None, max_length=250)
    referencia: str | None = Field(default=None, max_length=250)
    negocio: str | None = Field(default=None, max_length=150)
    zona_id: int | None = None
    cobrador_id: int | None = None
    lat: Decimal | None = Field(default=None, ge=-90, le=90)
    lng: Decimal | None = Field(default=None, ge=-180, le=180)
    observaciones: str | None = None
    activo: bool | None = None
    aval: AvalIn | None = None

    _u = field_validator("nombres", "apellidos")(_upper)


class ListaNegraIn(BaseModel):
    lista_negra: bool
    motivo: str | None = Field(default=None, max_length=250)


class ZonaMini(ORMModel):
    id: int
    nombre: str


class UsuarioMini(ORMModel):
    id: int
    nombre: str


class ClienteListItem(ORMModel):
    id: int
    dni: str | None
    nombre_completo: str
    celular: str | None
    direccion: str | None
    negocio: str | None
    zona: ZonaMini | None
    cobrador: UsuarioMini | None
    calificacion: Calificacion
    lista_negra: bool
    activo: bool


class ClienteOut(ClienteListItem):
    nombres: str
    apellidos: str
    celular2: str | None
    referencia: str | None
    zona_id: int | None
    cobrador_id: int | None
    lat: Decimal | None
    lng: Decimal | None
    foto_dni: str | None
    foto_negocio: str | None
    motivo_lista_negra: str | None
    observaciones: str | None
    aval: AvalOut | None
    created_at: datetime
