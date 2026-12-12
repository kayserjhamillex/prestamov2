from datetime import date
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.v1.creditos import get_credito_visible, scope_creditos
from app.core.audit import audit
from app.core.deps import CurrentUser, DbSession, WriterUser
from app.core.time import today
from app.models import Cliente, Credito, Rol, Visita
from app.schemas.caja import RutaItem, VisitaIn, VisitaOut
from app.services import creditos as csvc
from app.services import ruta as svc
from app.services.config_loader import load_config
from app.services.pagos import fecha_corte

router = APIRouter(prefix="/ruta", tags=["ruta"])


@router.get("/hoy", response_model=list[RutaItem])
def ruta_hoy(
    db: DbSession,
    user: CurrentUser,
    response: Response,
    cobrador_id: int | None = None,
    zona_id: int | None = None,
    todos: bool = False,
) -> list[RutaItem]:
    """Créditos activos a visitar hoy: los que tienen cuota de hoy o atrasos (o todos con `todos=true`)."""
    csvc.asegurar_estados_hoy(db)
    db.commit()
    hoy = today()
    cfg = load_config(db)
    stmt = (
        scope_creditos(select(Credito), user)
        .join(Cliente, Cliente.id == Credito.cliente_id)
        .where(Credito.estado.in_(csvc.ACTIVOS))
        .options(selectinload(Credito.cuotas))
    )
    if cobrador_id and user.rol != Rol.COBRADOR:
        stmt = stmt.where((Credito.cobrador_id == cobrador_id) | (Cliente.cobrador_id == cobrador_id))
    if zona_id:
        stmt = stmt.where(Cliente.zona_id == zona_id)
    creditos = db.scalars(stmt.order_by(Cliente.zona_id, Cliente.direccion, Cliente.apellidos)).unique().all()

    visitas = {
        v.credito_id: v
        for v in db.scalars(
            select(Visita)
            .where(Visita.fecha == hoy, Visita.credito_id.in_([c.id for c in creditos]))
            .order_by(Visita.id)
        )
    }
    promesas = set(
        db.scalars(
            select(Visita.credito_id).where(Visita.fecha_promesa == hoy, Visita.promesa_cumplida.is_(None))
        )
    )
    items: list[RutaItem] = []
    for c in creditos:
        vencido, mora, n = svc.monto_vencido(c, hoy, cfg)
        if not todos and n == 0 and c.id not in promesas:
            continue
        cli = c.cliente
        v = visitas.get(c.id)
        items.append(
            RutaItem(
                credito_id=c.id,
                codigo=c.codigo,
                cliente_id=cli.id,
                cliente=cli.nombre_completo,
                celular=cli.celular,  # la ruta muestra el celular completo: el cobrador debe poder llamar
                direccion=cli.direccion,
                referencia=cli.referencia,
                negocio=cli.negocio,
                zona=cli.zona.nombre if cli.zona else None,
                lat=cli.lat,
                lng=cli.lng,
                cuota=c.cuota,
                saldo=c.saldo,
                vencido=vencido,
                mora=mora,
                a_cobrar=vencido + mora,
                cuotas_vencidas=n,
                dias_atraso=c.dias_atraso,
                estado=c.estado.value,
                frecuencia=c.frecuencia.value,
                visita_hoy=v.resultado if v else None,
                promesa_hoy=c.id in promesas,
            )
        )
    response.headers["Cache-Control"] = "no-store"
    return items


@router.post("/visitas", response_model=VisitaOut, status_code=status.HTTP_201_CREATED)
def registrar_visita(
    data: VisitaIn, db: DbSession, user: WriterUser, request: Request, response: Response
) -> Visita:
    credito = get_credito_visible(db, data.credito_id, user)
    if credito.estado not in csvc.ACTIVOS:
        raise HTTPException(status.HTTP_409_CONFLICT, "El crédito no está activo")
    fecha = fecha_corte(data.fecha, user)
    vencido, mora, _ = svc.monto_vencido(credito, fecha, load_config(db))
    v, creada = svc.registrar_no_pago(
        db, credito, user, fecha=fecha, motivo=data.motivo, fecha_promesa=data.fecha_promesa,
        monto_promesa=data.monto_promesa, observacion=data.observacion, lat=data.lat, lng=data.lng,
        idempotency_key=data.idempotency_key, esperado=vencido + mora,
    )  # fmt: skip
    if not creada:
        response.status_code = status.HTTP_200_OK
        return v
    audit(db, user=user, accion="VISITA_NO_PAGO", entidad="credito", entidad_id=credito.id,
          despues={"motivo": data.motivo.value, "promesa": str(data.fecha_promesa or "")}, request=request)  # fmt: skip
    db.commit()
    return v


@router.get("/visitas", response_model=list[VisitaOut])
def listar_visitas(
    db: DbSession, user: CurrentUser, fecha: date | None = None, credito_id: int | None = None
) -> list[Visita]:
    stmt = select(Visita)
    if credito_id:
        get_credito_visible(db, credito_id, user)
        stmt = stmt.where(Visita.credito_id == credito_id)
    else:
        stmt = stmt.where(Visita.fecha == (fecha or today()))
        if user.rol == Rol.COBRADOR:
            stmt = stmt.where(Visita.cobrador_id == user.id)
    return list(db.scalars(stmt.order_by(Visita.id.desc()).limit(500)))


@router.get("/resumen")
def resumen_dia(db: DbSession, user: CurrentUser, fecha: date | None = None) -> dict:
    """Avance del cobrador: visitas por resultado y monto cobrado vs. esperado."""
    f = fecha or today()
    stmt = select(Visita).where(Visita.fecha == f)
    if user.rol == Rol.COBRADOR:
        stmt = stmt.where(Visita.cobrador_id == user.id)
    visitas = list(db.scalars(stmt))
    por = {"PAGO": 0, "PARCIAL": 0, "NO_PAGO": 0}
    esperado = Decimal("0")
    for v in visitas:
        por[v.resultado.value] += 1
        esperado += v.monto_esperado or 0
    return {"fecha": f, "visitas": len(visitas), "por_resultado": por, "esperado_visitado": esperado}
