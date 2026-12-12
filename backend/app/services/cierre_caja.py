"""Reporte de cierre de caja (arqueo por denominaciones) en A4."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import TZ
from app.models import CajaSesion, CategoriaGasto, Empresa, Usuario
from app.services import pdf

CONCEPTOS = {
    "INGRESO_PAGO": "Cobranza",
    "INGRESO_TRANSFERENCIA": "Transferencias recibidas",
    "INGRESO_AJUSTE": "Ajustes (ingreso)",
    "EGRESO_DESEMBOLSO": "Desembolsos",
    "EGRESO_GASTO": "Gastos",
    "EGRESO_TRANSFERENCIA": "Transferencias enviadas",
    "EGRESO_ANULACION": "Anulaciones de pagos",
    "EGRESO_AJUSTE": "Ajustes (egreso)",
}


def html(db: Session, sesion: CajaSesion, detalle) -> str:
    emp = db.get(Empresa, 1)
    cats = {c.id: c.nombre for c in db.scalars(select(CategoriaGasto))}
    cerrado_por = db.get(Usuario, sesion.cerrado_por) if sesion.cerrado_por else None
    return pdf.render_html(
        "cierre_caja.html",
        s=sesion,
        d=detalle,
        emp=emp,
        logo=pdf.logo_data_uri(emp.logo_path if emp else None),
        conceptos=CONCEPTOS,
        cats=cats,
        cerrado_por=cerrado_por,
        tz=TZ,
    )
