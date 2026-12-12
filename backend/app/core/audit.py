from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from fastapi import Request
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.core.deps import client_ip
from app.models import Auditoria, Usuario


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_jsonable(v) for v in value]
    return value


SENSITIVE = {"password_hash"}


def snapshot(obj: Any) -> dict[str, Any]:
    """Columnas de una entidad ORM como dict serializable (para antes/después)."""
    mapper = inspect(obj).mapper
    return {c.key: _jsonable(getattr(obj, c.key)) for c in mapper.column_attrs if c.key not in SENSITIVE}


def audit(
    db: Session,
    *,
    user: Usuario | None,
    accion: str,
    entidad: str,
    entidad_id: Any = None,
    antes: Any = None,
    despues: Any = None,
    request: Request | None = None,
) -> None:
    """Registra una acción crítica. Se guarda en la misma transacción que el cambio."""
    db.add(
        Auditoria(
            usuario_id=user.id if user else None,
            accion=accion,
            entidad=entidad,
            entidad_id=str(entidad_id) if entidad_id is not None else None,
            antes=_jsonable(antes),
            despues=_jsonable(despues),
            ip=client_ip(request) if request else None,
            user_agent=(request.headers.get("user-agent", "")[:250] if request else None),
        )
    )
