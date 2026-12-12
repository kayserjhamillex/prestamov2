from collections.abc import Callable
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_token
from app.models import Rol, Usuario

bearer = HTTPBearer(auto_error=False)

DbSession = Annotated[Session, Depends(get_db)]


def get_current_user(
    db: DbSession,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Usuario:
    unauthorized = HTTPException(
        status.HTTP_401_UNAUTHORIZED, "No autenticado", headers={"WWW-Authenticate": "Bearer"}
    )
    if creds is None:
        raise unauthorized
    try:
        payload = decode_token(creds.credentials, "access")
    except jwt.PyJWTError:
        raise unauthorized from None
    user = db.get(Usuario, int(payload["sub"]))
    if user is None or not user.activo:
        raise unauthorized
    return user


CurrentUser = Annotated[Usuario, Depends(get_current_user)]


def require_roles(*roles: Rol) -> Callable[[Usuario], Usuario]:
    def checker(user: CurrentUser) -> Usuario:
        if user.rol not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "No tiene permiso para esta acción")
        return user

    return checker


# Atajos de permisos
AdminUser = Annotated[Usuario, Depends(require_roles(Rol.ADMIN))]
StaffUser = Annotated[Usuario, Depends(require_roles(Rol.ADMIN, Rol.CAJERO))]
WriterUser = Annotated[Usuario, Depends(require_roles(Rol.ADMIN, Rol.CAJERO, Rol.COBRADOR))]


def client_ip(request: Request) -> str | None:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else None
