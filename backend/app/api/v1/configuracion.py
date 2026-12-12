from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, HTTPException, Request, UploadFile, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.audit import audit, snapshot
from app.core.database import Base
from app.core.deps import AdminUser, CurrentUser, DbSession
from app.core.uploads import save_image
from app.models import (
    CategoriaGasto,
    Denominacion,
    Empresa,
    Feriado,
    Parametro,
    PlanCredito,
    SerieComprobante,
    TramoMora,
    Zona,
)
from app.schemas import configuracion as s
from app.services.config_loader import load_config

router = APIRouter(prefix="/config", tags=["configuración"])


def _commit_or_conflict(db: DbSession, msg: str) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, msg) from None


def _get_or_404(db: DbSession, model: type[Base], key: Any) -> Any:
    obj = db.get(model, key)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Registro no encontrado")
    return obj


# ---------- Empresa ----------
@router.get("/empresa", response_model=s.EmpresaOut)
def get_empresa(db: DbSession, _: CurrentUser) -> Empresa:
    return _get_or_404(db, Empresa, 1)


@router.put("/empresa", response_model=s.EmpresaOut)
def put_empresa(data: s.EmpresaIn, db: DbSession, admin: AdminUser, request: Request) -> Empresa:
    emp = _get_or_404(db, Empresa, 1)
    antes = snapshot(emp)
    for k, v in data.model_dump().items():
        setattr(emp, k, v)
    audit(db, user=admin, accion="ACTUALIZAR", entidad="empresa", entidad_id=1,
          antes=antes, despues=snapshot(emp), request=request)  # fmt: skip
    db.commit()
    return emp


@router.post("/empresa/logo", response_model=s.EmpresaOut)
def upload_logo(file: UploadFile, db: DbSession, admin: AdminUser, request: Request) -> Empresa:
    emp = _get_or_404(db, Empresa, 1)
    emp.logo_path = save_image(file, "empresa")
    audit(db, user=admin, accion="ACTUALIZAR_LOGO", entidad="empresa", entidad_id=1, request=request)
    db.commit()
    return emp


# ---------- Parámetros ----------
@router.get("/parametros", response_model=list[s.ParametroOut])
def list_parametros(db: DbSession, _: CurrentUser) -> list[Parametro]:
    return list(
        db.scalars(
            select(Parametro)
            .where(~Parametro.clave.startswith("_", autoescape=True))
            .order_by(Parametro.clave)
        )
    )


@router.put("/parametros/{clave}", response_model=s.ParametroOut)
def put_parametro(
    clave: str, data: s.ParametroIn, db: DbSession, admin: AdminUser, request: Request
) -> Parametro:
    if clave.startswith("_"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Registro no encontrado")
    p = _get_or_404(db, Parametro, clave)
    antes = p.valor
    # Normaliza números a string decimal para no perder precisión en JSON.
    valor = str(data.valor) if isinstance(data.valor, float | Decimal) else data.valor
    p.valor = valor
    db.flush()
    try:  # un valor que rompa la configuración dejaría todos los cálculos en error
        load_config(db)
    except (ValueError, TypeError, ArithmeticError, AttributeError) as e:
        db.rollback()
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Valor inválido para {clave}") from e
    audit(db, user=admin, accion="CAMBIAR_PARAMETRO", entidad="parametro", entidad_id=clave,
          antes=antes, despues=valor, request=request)  # fmt: skip
    db.commit()
    return p


# ---------- CRUD genérico para catálogos simples ----------
def _register_crud(
    path: str,
    model: type[Base],
    schema_in: type,
    schema_out: type,
    *,
    pk_type: type = int,
    order_by: Any,
    conflict_msg: str,
) -> None:
    entidad = model.__tablename__

    @router.get(f"/{path}", response_model=list[schema_out], name=f"listar_{path}")
    def _list(db: DbSession, _: CurrentUser) -> list:
        order = order_by if isinstance(order_by, tuple) else (order_by,)
        return list(db.scalars(select(model).order_by(*order)))

    @router.post(f"/{path}", response_model=schema_out, status_code=201, name=f"crear_{path}")
    def _create(data: schema_in, db: DbSession, admin: AdminUser, request: Request):  # type: ignore[valid-type]
        obj = model(**data.model_dump())
        db.add(obj)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            raise HTTPException(status.HTTP_409_CONFLICT, conflict_msg) from None
        audit(db, user=admin, accion="CREAR", entidad=entidad, despues=snapshot(obj), request=request)
        _commit_or_conflict(db, conflict_msg)
        return obj

    @router.put(f"/{path}/{{key}}", response_model=schema_out, name=f"actualizar_{path}")
    def _update(key: pk_type, data: schema_in, db: DbSession, admin: AdminUser, request: Request):  # type: ignore[valid-type]
        obj = _get_or_404(db, model, key)
        antes = snapshot(obj)
        for k, v in data.model_dump().items():
            setattr(obj, k, v)
        audit(db, user=admin, accion="ACTUALIZAR", entidad=entidad, entidad_id=key,
              antes=antes, despues=snapshot(obj), request=request)  # fmt: skip
        _commit_or_conflict(db, conflict_msg)
        return obj

    @router.delete(f"/{path}/{{key}}", status_code=204, name=f"eliminar_{path}")
    def _delete(key: pk_type, db: DbSession, admin: AdminUser, request: Request) -> None:  # type: ignore[valid-type]
        obj = _get_or_404(db, model, key)
        audit(db, user=admin, accion="ELIMINAR", entidad=entidad, entidad_id=key,
              antes=snapshot(obj), request=request)  # fmt: skip
        db.delete(obj)
        _commit_or_conflict(db, "No se puede eliminar: el registro está en uso. Desactívelo.")


_register_crud(
    "planes",
    PlanCredito,
    s.PlanIn,
    s.PlanOut,
    order_by=(PlanCredito.frecuencia, PlanCredito.n_cuotas),
    conflict_msg="Ese plazo ya existe",
)
_register_crud(
    "tramos-mora",
    TramoMora,
    s.TramoMoraIn,
    s.TramoMoraOut,
    order_by=TramoMora.dias_desde,
    conflict_msg="Tramo duplicado",
)
_register_crud(
    "feriados",
    Feriado,
    s.FeriadoIn,
    s.FeriadoOut,
    pk_type=date,
    order_by=Feriado.fecha,
    conflict_msg="Ese feriado ya existe",
)
_register_crud("zonas", Zona, s.ZonaIn, s.ZonaOut, order_by=Zona.nombre, conflict_msg="La zona ya existe")
_register_crud(
    "series",
    SerieComprobante,
    s.SerieIn,
    s.SerieOut,
    order_by=SerieComprobante.serie,
    conflict_msg="La serie ya existe",
)
_register_crud("categorias-gasto", CategoriaGasto, s.CategoriaIn, s.CategoriaOut,
               order_by=CategoriaGasto.nombre, conflict_msg="La categoría ya existe")  # fmt: skip


@router.get("/denominaciones", response_model=list[s.DenominacionOut])
def list_denominaciones(db: DbSession, _: CurrentUser) -> list[Denominacion]:
    return list(db.scalars(select(Denominacion).order_by(Denominacion.valor.desc())))


@router.patch("/denominaciones/{valor}", response_model=s.DenominacionOut)
def toggle_denominacion(valor: Decimal, activo: bool, db: DbSession, admin: AdminUser) -> Denominacion:
    d = _get_or_404(db, Denominacion, valor)
    d.activo = activo
    db.commit()
    return d
