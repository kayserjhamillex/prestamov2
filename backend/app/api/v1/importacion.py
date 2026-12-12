from datetime import date
from decimal import Decimal

from fastapi import APIRouter, File, HTTPException, Request, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.audit import audit
from app.core.deps import AdminUser, DbSession
from app.core.time import today
from app.models import Importacion, Rol, Usuario
from app.services import importador as svc

router = APIRouter(prefix="/importacion", tags=["importacion"])


class FilaIn(BaseModel):
    fila: int
    nombre: str = Field(max_length=200)
    grupo: str = Field(default="", max_length=20)
    frecuencia: str = "DIARIO"
    n_cuotas: int | None = Field(default=None, ge=1, le=400)
    cuota: Decimal | None = Field(default=None, gt=0, le=100_000, decimal_places=2)
    saldo: Decimal | None = Field(default=None, ge=0, le=1_000_000, decimal_places=2)
    mora_excel: Decimal | None = None
    celular: str | None = Field(default=None, max_length=15)
    referencia: str | None = Field(default=None, max_length=250)
    zona: str | None = Field(default=None, max_length=80)
    observacion: str | None = Field(default=None, max_length=300)
    incluir: bool = True

    def to_fila(self) -> svc.Fila:
        d = self.model_dump()
        d["celular"] = (d["celular"] or "").strip() or None
        d["zona"] = (d["zona"] or "").strip() or None
        return svc.Fila(**d)


class ValidarIn(BaseModel):
    filas: list[FilaIn] = Field(max_length=svc.MAX_FILAS)


class ConfirmarIn(ValidarIn):
    archivo: str = Field(default="excel.xlsx", max_length=200)
    fecha_inicio: date
    cobrador_id: int | None = None


def _resumen(filas: list[svc.Fila]) -> dict:
    incl = [f for f in filas if f.incluir]
    return {
        "total": len(filas),
        "incluidas": len(incl),
        "con_error": sum(1 for f in incl if f.errores),
        "con_advertencia": sum(1 for f in incl if f.advertencias and not f.errores),
        "saldo": str(sum((f.saldo or Decimal("0") for f in incl if not f.errores), Decimal("0"))),
    }


@router.post("/previsualizar")
async def previsualizar(db: DbSession, _: AdminUser, archivo: UploadFile = File(...)) -> dict:
    contenido = await archivo.read(svc.MAX_BYTES + 1)
    filas, meta = svc.leer_excel(contenido)
    svc.sugerir_zonas(db, filas)
    svc.validar(db, filas)
    # Por defecto se excluyen las filas con error: el usuario las corrige y las vuelve a incluir.
    for f in filas:
        f.incluir = not f.errores
    return {
        "meta": meta | {"archivo": archivo.filename},
        "resumen": _resumen(filas),
        "filas": [svc.a_dict(f) for f in filas],
    }


@router.post("/validar")
def validar(data: ValidarIn, db: DbSession, _: AdminUser) -> dict:
    filas = svc.validar(db, [f.to_fila() for f in data.filas])
    return {"resumen": _resumen(filas), "filas": [svc.a_dict(f) for f in filas]}


@router.post("/confirmar")
def confirmar(data: ConfirmarIn, db: DbSession, admin: AdminUser, request: Request) -> dict:
    hoy = today()
    if abs((data.fecha_inicio - hoy).days) > 31:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "La fecha de inicio debe estar dentro de un mes de hoy"
        )
    if data.cobrador_id:
        cob = db.get(Usuario, data.cobrador_id)
        if cob is None or cob.rol != Rol.COBRADOR or not cob.activo:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Cobrador no válido")
    filas = [f.to_fila() for f in data.filas]
    creados = svc.importar(db, filas, admin, data.fecha_inicio, data.cobrador_id)
    resumen = {k: str(v) for k, v in creados.items()}
    imp = Importacion(archivo=data.archivo, usuario_id=admin.id, filas_archivo=len(filas),
                      filas_importadas=creados["creditos"], resumen=resumen | {"fecha_inicio": data.fecha_inicio.isoformat()})  # fmt: skip
    db.add(imp)
    db.flush()
    audit(db, user=admin, accion="IMPORTAR_EXCEL", entidad="importacion", entidad_id=imp.id, despues=imp.resumen,
          request=request)  # fmt: skip
    db.commit()
    return {"id": imp.id, **resumen}


@router.get("/historial")
def historial(db: DbSession, _: AdminUser) -> list[dict]:
    return [
        {"id": i.id, "archivo": i.archivo, "fecha": i.fecha, "filas_archivo": i.filas_archivo,
         "filas_importadas": i.filas_importadas, "resumen": i.resumen}
        for i in db.scalars(select(Importacion).order_by(Importacion.id.desc()).limit(50))
    ]  # fmt: skip
