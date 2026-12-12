from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import Select, or_, select
from sqlalchemy.exc import IntegrityError

from app.core.audit import audit, snapshot
from app.core.config import settings
from app.core.deps import AdminUser, CurrentUser, DbSession, StaffUser, WriterUser
from app.core.masking import can_see_personal_data, mask
from app.core.pagination import PageParams, page_params, paginate
from app.core.uploads import save_image
from app.models import Aval, Calificacion, Cliente, Rol, Usuario, Zona, usuario_zonas
from app.schemas.cliente import (
    ClienteCreate,
    ClienteListItem,
    ClienteOut,
    ClienteUpdate,
    ListaNegraIn,
)
from app.schemas.common import Page

router = APIRouter(prefix="/clientes", tags=["clientes"])


def scope_clientes(stmt: Select, user: Usuario) -> Select:
    """El cobrador solo ve clientes asignados a él o de sus zonas."""
    if user.rol != Rol.COBRADOR:
        return stmt
    zonas_cobrador = select(usuario_zonas.c.zona_id).where(usuario_zonas.c.usuario_id == user.id)
    return stmt.where(or_(Cliente.cobrador_id == user.id, Cliente.zona_id.in_(zonas_cobrador)))


def get_cliente_visible(db: DbSession, cliente_id: int, user: Usuario) -> Cliente:
    cliente = db.scalar(scope_clientes(select(Cliente).where(Cliente.id == cliente_id), user))
    if cliente is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cliente no encontrado")
    return cliente


def _validate_refs(db: DbSession, zona_id: int | None, cobrador_id: int | None) -> None:
    if zona_id is not None and db.get(Zona, zona_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "La zona no existe")
    if cobrador_id is not None:
        cob = db.get(Usuario, cobrador_id)
        if cob is None or cob.rol != Rol.COBRADOR:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "El cobrador no existe")


def _masked(c: Cliente, user: Usuario) -> ClienteListItem:
    item = ClienteListItem.model_validate(c)
    if not can_see_personal_data(user.rol):
        item.dni = mask(item.dni)
        item.celular = mask(item.celular)
    return item


@router.get("", response_model=Page[ClienteListItem])
def listar(
    db: DbSession,
    user: CurrentUser,
    params: Annotated[PageParams, Depends(page_params)],
    q: str | None = None,
    zona_id: int | None = None,
    cobrador_id: int | None = None,
    calificacion: Calificacion | None = None,
    lista_negra: bool | None = None,
    activo: bool | None = True,
    orden: Literal["nombre", "reciente"] = "nombre",
) -> dict:
    stmt = scope_clientes(select(Cliente), user)
    if q:
        q = q.strip()
        like = f"%{q}%"
        stmt = stmt.where(
            or_(
                Cliente.dni.startswith(q, autoescape=True),
                Cliente.apellidos.ilike(like),
                Cliente.nombres.ilike(like),
            )
        )
    if zona_id:
        stmt = stmt.where(Cliente.zona_id == zona_id)
    if cobrador_id:
        stmt = stmt.where(Cliente.cobrador_id == cobrador_id)
    if calificacion:
        stmt = stmt.where(Cliente.calificacion == calificacion)
    if lista_negra is not None:
        stmt = stmt.where(Cliente.lista_negra == lista_negra)
    if activo is not None:
        stmt = stmt.where(Cliente.activo == activo)
    stmt = stmt.order_by(
        Cliente.created_at.desc() if orden == "reciente" else Cliente.apellidos,
        Cliente.nombres,
    )
    items, total = paginate(db, stmt, params)
    return {
        "items": [_masked(c, user) for c in items],
        "total": total,
        "page": params.page,
        "size": params.size,
    }


@router.get("/{cliente_id}", response_model=ClienteOut)
def detalle(cliente_id: int, db: DbSession, user: CurrentUser) -> Cliente:
    return get_cliente_visible(db, cliente_id, user)


@router.post("", response_model=ClienteOut, status_code=status.HTTP_201_CREATED)
def crear(data: ClienteCreate, db: DbSession, user: WriterUser, request: Request) -> Cliente:
    if db.scalar(select(Cliente.id).where(Cliente.dni == data.dni)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Ya existe un cliente con ese DNI")
    _validate_refs(db, data.zona_id, data.cobrador_id)
    values = data.model_dump(exclude={"aval"})
    if user.rol == Rol.COBRADOR:
        values["cobrador_id"] = user.id
    cliente = Cliente(**values)
    if data.aval:
        cliente.aval = Aval(**data.aval.model_dump())
    db.add(cliente)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Ya existe un cliente con ese DNI") from None
    audit(db, user=user, accion="CREAR", entidad="cliente", entidad_id=cliente.id,
          despues=snapshot(cliente), request=request)  # fmt: skip
    db.commit()
    return cliente


@router.patch("/{cliente_id}", response_model=ClienteOut)
def actualizar(
    cliente_id: int, data: ClienteUpdate, db: DbSession, user: StaffUser, request: Request
) -> Cliente:
    cliente = get_cliente_visible(db, cliente_id, user)
    values = data.model_dump(exclude_unset=True, exclude={"aval"})
    if "dni" in values and values["dni"] != cliente.dni:
        if db.scalar(select(Cliente.id).where(Cliente.dni == values["dni"], Cliente.id != cliente.id)):
            raise HTTPException(status.HTTP_409_CONFLICT, "Ya existe un cliente con ese DNI")
    _validate_refs(db, values.get("zona_id"), values.get("cobrador_id"))
    antes = snapshot(cliente)
    for k, v in values.items():
        setattr(cliente, k, v)
    if "aval" in data.model_fields_set:
        if data.aval is None:
            cliente.aval = None
        elif cliente.aval:
            for k, v in data.aval.model_dump().items():
                setattr(cliente.aval, k, v)
        else:
            cliente.aval = Aval(**data.aval.model_dump())
    audit(db, user=user, accion="ACTUALIZAR", entidad="cliente", entidad_id=cliente.id,
          antes=antes, despues=snapshot(cliente), request=request)  # fmt: skip
    db.commit()
    return cliente


@router.put("/{cliente_id}/lista-negra", response_model=ClienteOut)
def lista_negra(
    cliente_id: int, data: ListaNegraIn, db: DbSession, admin: AdminUser, request: Request
) -> Cliente:
    cliente = get_cliente_visible(db, cliente_id, admin)
    if data.lista_negra and not (data.motivo and data.motivo.strip()):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Indique el motivo")
    antes = snapshot(cliente)
    cliente.lista_negra = data.lista_negra
    cliente.motivo_lista_negra = data.motivo if data.lista_negra else None
    audit(db, user=admin, accion="LISTA_NEGRA" if data.lista_negra else "QUITAR_LISTA_NEGRA",
          entidad="cliente", entidad_id=cliente.id, antes=antes, despues=snapshot(cliente),
          request=request)  # fmt: skip
    db.commit()
    return cliente


@router.post("/{cliente_id}/fotos/{tipo}", response_model=ClienteOut)
def subir_foto(
    cliente_id: int,
    tipo: Literal["dni", "negocio"],
    file: UploadFile,
    db: DbSession,
    user: WriterUser,
    request: Request,
) -> Cliente:
    cliente = get_cliente_visible(db, cliente_id, user)
    path = save_image(file, f"clientes/{cliente.id}")
    setattr(cliente, f"foto_{tipo}", path)
    audit(db, user=user, accion=f"FOTO_{tipo.upper()}", entidad="cliente", entidad_id=cliente.id,
          request=request)  # fmt: skip
    db.commit()
    return cliente


@router.get("/{cliente_id}/fotos/{tipo}")
def ver_foto(
    cliente_id: int, tipo: Literal["dni", "negocio"], db: DbSession, user: CurrentUser
) -> FileResponse:
    cliente = get_cliente_visible(db, cliente_id, user)
    rel = getattr(cliente, f"foto_{tipo}")
    if not rel:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sin foto")
    base = Path(settings.UPLOAD_DIR).resolve()
    path = (base / rel).resolve()
    if base not in path.parents or not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sin foto")
    return FileResponse(path, headers={"Cache-Control": "private, max-age=300"})
