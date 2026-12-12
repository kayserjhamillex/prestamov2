"""Comprobante de pago: ticket térmico 80/58 mm y A4, con QR de verificación."""

from fastapi import Response
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.core.masking import mask
from app.models import Empresa, Pago
from app.services import pagos as psvc
from app.services import pdf

ANCHOS = {"ticket80": 80, "ticket58": 58}


def html(db: Session, pago: Pago, formato: str, publico: bool = False) -> str:
    emp = db.get(Empresa, 1)
    url = psvc.comprobante_publico_url(pago)
    cli = pago.credito.cliente
    cubiertas = [d.numero for d in pago.detalle if d.completo_cuota]
    parciales = [d.numero for d in pago.detalle if not d.completo_cuota and (d.interes + d.capital) > 0]
    ctx = {
        "p": pago,
        "c": pago.credito,
        "cli": cli,
        "dni": mask(cli.dni, 3) if publico else cli.dni,
        "emp": emp,
        "logo": pdf.logo_data_uri(emp.logo_path if emp else None),
        "qr": pdf.qr_data_uri(url),
        "url": url,
        "cubiertas": cubiertas,
        "parciales": parciales,
    }
    if formato == "a4":
        return pdf.render_html("comprobante_a4.html", **ctx)
    ancho = ANCHOS[formato]
    # Alto estimado según el contenido (WeasyPrint requiere tamaño de página fijo).
    lineas_extra = (
        (1 if pago.aplicado_mora else 0) + (1 if pago.descuento else 0) + (2 if cubiertas or parciales else 0)
    )
    alto = 112 + 4 * lineas_extra + (12 if pago.anulado else 0) + (22 if ctx["logo"] else 0)
    if ancho < 70:
        alto += 12  # en 58 mm los textos largos ocupan más líneas
    return pdf.render_html("ticket.html", **ctx, ancho=ancho, alto=alto, compacto=ancho < 70)


def respuesta(db: Session, pago: Pago, formato: str, fmt: str, publico: bool = False) -> Response:
    doc = html(db, pago, formato, publico)
    if fmt == "html":
        return HTMLResponse(doc)
    return Response(
        pdf.html_to_pdf(doc),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{pago.comprobante}.pdf"'},
    )
