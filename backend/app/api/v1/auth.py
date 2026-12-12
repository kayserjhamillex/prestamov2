from datetime import UTC, datetime

import jwt
from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select

from app.core.audit import audit
from app.core.deps import CurrentUser, DbSession
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models import RefreshToken, Usuario
from app.schemas.auth import LoginIn, PasswordChange, RefreshIn, TokenOut, UsuarioOut

router = APIRouter(prefix="/auth", tags=["auth"])


def _issue_tokens(db: DbSession, user: Usuario) -> TokenOut:
    refresh, jti, exp = create_refresh_token(user.id)
    db.add(RefreshToken(usuario_id=user.id, jti=jti, expira_at=exp))
    return TokenOut(access_token=create_access_token(user.id, user.rol.value), refresh_token=refresh)


@router.post("/login", response_model=TokenOut)
def login(data: LoginIn, db: DbSession, request: Request) -> TokenOut:
    user = db.scalar(select(Usuario).where(Usuario.username == data.username))
    if user is None or not user.activo or not verify_password(data.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Usuario o contraseña incorrectos")
    user.ultimo_login = datetime.now(UTC)
    tokens = _issue_tokens(db, user)
    audit(db, user=user, accion="LOGIN", entidad="usuario", entidad_id=user.id, request=request)
    db.commit()
    return tokens


@router.post("/refresh", response_model=TokenOut)
def refresh(data: RefreshIn, db: DbSession) -> TokenOut:
    invalid = HTTPException(status.HTTP_401_UNAUTHORIZED, "Sesión expirada, ingrese nuevamente")
    try:
        payload = decode_token(data.refresh_token, "refresh")
    except jwt.PyJWTError:
        raise invalid from None
    stored = db.scalar(select(RefreshToken).where(RefreshToken.jti == payload["jti"]).with_for_update())
    if stored is None:
        raise invalid
    if stored.revocado_at is not None:
        # Reuso de un refresh ya rotado: posible robo. Se revocan todas las sesiones del usuario.
        for t in db.scalars(
            select(RefreshToken).where(
                RefreshToken.usuario_id == stored.usuario_id, RefreshToken.revocado_at.is_(None)
            )
        ):
            t.revocado_at = datetime.now(UTC)
        db.commit()
        raise invalid
    user = db.get(Usuario, stored.usuario_id)
    if user is None or not user.activo:
        raise invalid
    stored.revocado_at = datetime.now(UTC)
    tokens = _issue_tokens(db, user)
    db.commit()
    return tokens


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(data: RefreshIn, db: DbSession) -> None:
    try:
        payload = decode_token(data.refresh_token, "refresh")
    except jwt.PyJWTError:
        return
    stored = db.scalar(select(RefreshToken).where(RefreshToken.jti == payload["jti"]))
    if stored and stored.revocado_at is None:
        stored.revocado_at = datetime.now(UTC)
        db.commit()


@router.get("/me", response_model=UsuarioOut)
def me(user: CurrentUser) -> Usuario:
    return user


@router.post("/cambiar-password", status_code=status.HTTP_204_NO_CONTENT)
def cambiar_password(data: PasswordChange, user: CurrentUser, db: DbSession, request: Request) -> None:
    if not verify_password(data.password_actual, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "La contraseña actual no es correcta")
    user.password_hash = hash_password(data.password_nueva)
    audit(db, user=user, accion="CAMBIAR_PASSWORD", entidad="usuario", entidad_id=user.id, request=request)
    db.commit()
