from dataclasses import asdict
from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app.api.v1.clientes import get_cliente_visible
from app.core.audit import audit
from app.core.deps import CurrentUser, DbSession, StaffUser
from app.core.time import today
from app.models import Empresa, Usuario
from app.services import alertas as alertas_svc
from app.services import creditos as csvc
from app.services import pdf
from app.services.reportes import consultas, export
from app.services.reportes.base import Filtros, Reporte, forzar_alcance
from app.services.reportes.dashboard import dashboard as dashboard_svc

router = APIRouter(prefix="/reportes", tags=["reportes"])
alertas_router = APIRouter(prefix="/alertas", tags=["alertas"])
Formato = Literal["json", "pdf", "xlsx", "html"]


def filtros(
    user: CurrentUser,
    desde: date | None = None,
    hasta: date | None = None,
    cobrador_id: int | None = None,
    zona_id: int | None = None,
    estado: str | None = None,
    dias: Annotated[int, Query(ge=1, le=90)] = 7,
    limite: Annotated[int, Query(ge=5, le=200)] = 20,
) -> Filtros:
    hoy = today()
    hasta = hasta or hoy
    desde = desde or hasta.replace(day=1)
    if desde > hasta:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "La fecha inicial es posterior a la final")
    if (hasta - desde) > timedelta(days=731):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "El rango máximo es de 2 años")
    return forzar_alcance(user, Filtros(desde, hasta, cobrador_id, zona_id, estado, dias, limite))


FiltrosDep = Annotated[Filtros, Depends(filtros)]


def _responder(db: DbSession, r: Reporte, formato: Formato, nombre: str) -> Response | dict:
    if formato == "json":
        return export.to_json(r)
    if formato == "xlsx":
        emp = db.get(Empresa, 1)
        data = export.to_excel(r, (emp.nombre_comercial or emp.razon_social) if emp else "")
        return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{nombre}.xlsx"'})  # fmt: skip
    html = export.to_html(db, r)
    if formato == "html":
        return HTMLResponse(html)
    return Response(pdf.html_to_pdf(html), media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{nombre}.pdf"'})  # fmt: skip


@router.get("/catalogo")
def catalogo(user: CurrentUser) -> list[dict]:
    return [r for r in consultas.CATALOGO if user.rol.value in r["roles"]]


@router.get("/dashboard")
def dashboard(db: DbSession, user: CurrentUser, f: FiltrosDep) -> dict:
    csvc.asegurar_estados_hoy(db)
    db.commit()
    data = dashboard_svc(db, user, f)
    data["alertas"] = alertas_svc.resumen_conteos(alertas_svc.calcular(db, user, f))
    return export._plano(data)


@router.get("/cliente/{cliente_id}")
def estado_cuenta(cliente_id: int, db: DbSession, user: CurrentUser, formato: Formato = "json"):
    cliente = get_cliente_visible(db, cliente_id, user)
    r = consultas.estado_cuenta(db, user, cliente)
    return _responder(db, r, formato, f"estado_cuenta_{cliente.dni or cliente.id}")


@router.get("/{clave}")
def reporte(clave: str, db: DbSession, user: CurrentUser, f: FiltrosDep, formato: Formato = "json"):
    meta = next((r for r in consultas.CATALOGO if r["clave"] == clave), None)
    if meta is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Reporte no encontrado")
    if user.rol.value not in meta["roles"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "No tiene acceso a este reporte")
    csvc.asegurar_estados_hoy(db)
    db.commit()
    r = consultas.REPORTES[clave](db, user, f)
    return _responder(db, r, formato, f"{clave}_{f.desde:%Y%m%d}_{f.hasta:%Y%m%d}")


# ------------------------------------------------------------------------------ alertas
class AlertaOut(BaseModel):
    tipo: str
    credito_id: int
    codigo: str | None
    cliente_id: int
    cliente: str
    celular: str | None
    zona: str
    cobrador: str
    monto: str
    dias_atraso: int
    cuotas_pendientes: int
    mensaje: str
    whatsapp_url: str | None
    recordado_hoy: bool


class AccionAlertaIn(BaseModel):
    tipo: Literal["VENCE_HOY", "ATRASO", "RENOVACION"]
    credito_ids: list[int] = Field(min_length=1, max_length=500)


def _seleccion(db, user: Usuario, f: Filtros, data: AccionAlertaIn) -> list[alertas_svc.Alerta]:
    ids = set(data.credito_ids)
    elegidas = [a for a in alertas_svc.calcular(db, user, f)[data.tipo] if a.credito_id in ids]
    if not elegidas:
        raise HTTPException(status.HTTP_409_CONFLICT, "Las alertas seleccionadas ya no están vigentes")
    return elegidas


@alertas_router.get("")
def listar(db: DbSession, user: CurrentUser, f: FiltrosDep) -> dict:
    csvc.asegurar_estados_hoy(db)
    db.commit()
    data = alertas_svc.calcular(db, user, f)
    try:
        webhook = alertas_svc.canal_configurado(db) is not None
    except ValueError:
        webhook = False
    return {
        "webhook": webhook,
        "alertas": {
            k: [AlertaOut(**(asdict(a) | {"monto": str(a.monto)})) for a in v] for k, v in data.items()
        },
    }


@alertas_router.post("/registrar", status_code=status.HTTP_204_NO_CONTENT)
def registrar_link(data: AccionAlertaIn, db: DbSession, user: CurrentUser, f: FiltrosDep) -> None:
    """El usuario abrió el link wa.me: se registra para no repetir el recordatorio hoy."""
    alertas_svc.registrar(db, _seleccion(db, user, f, data), "WHATSAPP_LINK", "ABIERTO", user)
    db.commit()


@alertas_router.post("/enviar")
def enviar(data: AccionAlertaIn, db: DbSession, user: StaffUser, f: FiltrosDep, request: Request) -> dict:
    try:
        canal = alertas_svc.canal_configurado(db)
    except ValueError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from e
    if canal is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Configure la URL del webhook en Configuración → Parámetros"
        )
    elegidas = _seleccion(db, user, f, data)
    ok, detalle = canal.enviar(elegidas)
    alertas_svc.registrar(db, elegidas, canal.nombre, "ENVIADO" if ok else "ERROR", user, detalle)
    audit(db, user=user, accion="ENVIAR_RECORDATORIOS", entidad="notificacion", entidad_id=None,
          despues={"tipo": data.tipo, "n": len(elegidas), "ok": ok, "detalle": detalle}, request=request)  # fmt: skip
    db.commit()
    if not ok:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detalle)
    return {"enviados": len(elegidas), "detalle": detalle}
