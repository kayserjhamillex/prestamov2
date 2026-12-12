from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.models import Rol
from app.schemas.common import ORMModel


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=128)


class RefreshIn(BaseModel):
    refresh_token: str


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class ZonaMini(ORMModel):
    id: int
    nombre: str


class UsuarioOut(ORMModel):
    id: int
    username: str
    nombre: str
    email: str | None
    celular: str | None
    rol: Rol
    activo: bool
    ultimo_login: datetime | None
    zonas: list[ZonaMini] = []


def _password_ok(v: str) -> str:
    if len(v) < 8 or not any(c.isdigit() for c in v) or not any(c.isalpha() for c in v):
        raise ValueError("La contraseña debe tener al menos 8 caracteres, letras y números")
    return v


class UsuarioCreate(BaseModel):
    username: str = Field(min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_.-]+$")
    nombre: str = Field(min_length=2, max_length=120)
    email: str | None = None
    celular: str | None = Field(default=None, max_length=15)
    rol: Rol
    password: str
    zona_ids: list[int] = []

    _pw = field_validator("password")(_password_ok)


class UsuarioUpdate(BaseModel):
    nombre: str | None = Field(default=None, min_length=2, max_length=120)
    email: str | None = None
    celular: str | None = Field(default=None, max_length=15)
    rol: Rol | None = None
    activo: bool | None = None
    zona_ids: list[int] | None = None


class PasswordChange(BaseModel):
    password_actual: str
    password_nueva: str

    _pw = field_validator("password_nueva")(_password_ok)


class PasswordReset(BaseModel):
    password: str

    _pw = field_validator("password")(_password_ok)
