from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import or_, select

from app.core.audit import audit, snapshot
from app.core.deps import AdminUser, DbSession, StaffUser
from app.core.pagination import PageParams, page_params, paginate
from app.core.security import hash_password
from app.models import Rol, Usuario, Zona
from app.schemas.auth import PasswordReset, UsuarioCreate, UsuarioOut, UsuarioUpdate
from app.schemas.common import Page

router = APIRouter(prefix="/usuarios", tags=["usuarios"])


def _zonas(db: DbSession, ids: list[int]) -> list[Zona]:
    zonas = list(db.scalars(select(Zona).where(Zona.id.in_(ids)))) if ids else []
    if len(zonas) != len(set(ids)):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Alguna zona no existe")
    return zonas


@router.get("", response_model=Page[UsuarioOut])
def listar(
    db: DbSession,
    _: StaffUser,
    params: Annotated[PageParams, Depends(page_params)],
    q: str | None = None,
    rol: Rol | None = None,
    activo: bool | None = None,
) -> dict:
    stmt = select(Usuario).order_by(Usuario.nombre)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Usuario.nombre.ilike(like), Usuario.username.ilike(like)))
    if rol:
        stmt = stmt.where(Usuario.rol == rol)
    if activo is not None:
        stmt = stmt.where(Usuario.activo == activo)
    items, total = paginate(db, stmt, params)
    return {"items": items, "total": total, "page": params.page, "size": params.size}


@router.post("", response_model=UsuarioOut, status_code=status.HTTP_201_CREATED)
def crear(data: UsuarioCreate, db: DbSession, admin: AdminUser, request: Request) -> Usuario:
    if db.scalar(select(Usuario.id).where(Usuario.username == data.username)):
        raise HTTPException(status.HTTP_409_CONFLICT, "El nombre de usuario ya existe")
    user = Usuario(
        username=data.username,
        nombre=data.nombre,
        email=data.email,
        celular=data.celular,
        rol=data.rol,
        password_hash=hash_password(data.password),
        zonas=_zonas(db, data.zona_ids),
    )
    db.add(user)
    db.flush()
    audit(db, user=admin, accion="CREAR", entidad="usuario", entidad_id=user.id,
          despues=snapshot(user), request=request)  # fmt: skip
    db.commit()
    return user


@router.patch("/{usuario_id}", response_model=UsuarioOut)
def actualizar(
    usuario_id: int, data: UsuarioUpdate, db: DbSession, admin: AdminUser, request: Request
) -> Usuario:
    user = db.get(Usuario, usuario_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuario no encontrado")
    if user.id == admin.id and (data.activo is False or (data.rol and data.rol != Rol.ADMIN)):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No puede desactivarse ni quitarse el rol ADMIN")
    antes = snapshot(user)
    values = data.model_dump(exclude_unset=True)
    zona_ids = values.pop("zona_ids", None)
    for k, v in values.items():
        setattr(user, k, v)
    if zona_ids is not None:
        user.zonas = _zonas(db, zona_ids)
    audit(db, user=admin, accion="ACTUALIZAR", entidad="usuario", entidad_id=user.id,
          antes=antes, despues=snapshot(user), request=request)  # fmt: skip
    db.commit()
    return user


@router.post("/{usuario_id}/reset-password", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(
    usuario_id: int, data: PasswordReset, db: DbSession, admin: AdminUser, request: Request
) -> None:
    user = db.get(Usuario, usuario_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuario no encontrado")
    user.password_hash = hash_password(data.password)
    audit(db, user=admin, accion="RESET_PASSWORD", entidad="usuario", entidad_id=user.id, request=request)
    db.commit()
