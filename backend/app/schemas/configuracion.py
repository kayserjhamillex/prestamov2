from datetime import date
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.models import Frecuencia
from app.schemas.common import ORMModel


class EmpresaIn(BaseModel):
    ruc: str = Field(default="", pattern=r"^(\d{11})?$")
    razon_social: str = Field(max_length=200)
    nombre_comercial: str = Field(default="", max_length=200)
    direccion: str = Field(default="", max_length=250)
    telefono: str = Field(default="", max_length=30)
    texto_contrato: str | None = None


class EmpresaOut(EmpresaIn, ORMModel):
    logo_path: str | None


class ParametroOut(ORMModel):
    clave: str
    valor: Any
    descripcion: str


class ParametroIn(BaseModel):
    valor: Any


class PlanIn(BaseModel):
    frecuencia: Frecuencia
    n_cuotas: int = Field(ge=1, le=400)
    tasa_total: Decimal = Field(ge=0, le=10, decimal_places=6)
    activo: bool = True


class PlanOut(PlanIn, ORMModel):
    id: int


class TramoMoraIn(BaseModel):
    dias_desde: int = Field(ge=1)
    dias_hasta: int | None = Field(default=None, ge=1)
    monto_dia: Decimal = Field(ge=0, decimal_places=2)


class TramoMoraOut(TramoMoraIn, ORMModel):
    id: int


class FeriadoIn(BaseModel):
    fecha: date
    descripcion: str = Field(min_length=1, max_length=120)


class FeriadoOut(FeriadoIn, ORMModel):
    pass


class ZonaIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=80)
    descripcion: str | None = Field(default=None, max_length=250)
    activo: bool = True

    @field_validator("nombre")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip().upper()


class ZonaOut(ZonaIn, ORMModel):
    id: int


class SerieIn(BaseModel):
    tipo: str = Field(min_length=1, max_length=30)
    serie: str = Field(min_length=1, max_length=10, pattern=r"^[A-Z0-9]+$")
    activo: bool = True


class SerieOut(SerieIn, ORMModel):
    id: int
    correlativo: int


class DenominacionOut(ORMModel):
    valor: Decimal
    tipo: str
    activo: bool


class CategoriaIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=80)
    activo: bool = True


class CategoriaOut(CategoriaIn, ORMModel):
    id: int
