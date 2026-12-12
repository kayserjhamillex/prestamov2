"""Render de documentos: Jinja2 → HTML → PDF (WeasyPrint).

El HTML se puede obtener siempre (vista previa y tests). WeasyPrint necesita Pango/Cairo,
que vienen en la imagen Docker; si no están, la API responde 503 con un mensaje claro.
"""

import base64
import io
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import qrcode
from fastapi import HTTPException, status
from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.core.config import settings
from app.core.time import TZ

TEMPLATES = Path(__file__).resolve().parent.parent / "templates" / "pdf"

_env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html"]))


def _soles(v: Any) -> str:
    if v is None:
        return "—"
    n = Decimal(str(v)).quantize(Decimal("0.01"))
    entero, dec = f"{abs(n):.2f}".split(".")
    entero = f"{int(entero):,}"
    return f"{'-' if n < 0 else ''}S/ {entero}.{dec}"


def _num(v: Any) -> str:
    return f"{Decimal(str(v)).quantize(Decimal('0.01')):,.2f}"


def _pct(v: Any, digits: int = 2) -> str:
    return "—" if v is None else f"{Decimal(str(v)) * 100:,.{digits}f} %"


def _fecha(v: date | datetime | None) -> str:
    if v is None:
        return "—"
    if isinstance(v, datetime):
        return v.astimezone(TZ).strftime("%d/%m/%Y %H:%M")
    return v.strftime("%d/%m/%Y")


DIAS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]

_env.filters.update(soles=_soles, num=_num, pct=_pct, fecha=_fecha, dia=lambda d: DIAS[d.weekday()])


def qr_data_uri(data: str) -> str:
    img = qrcode.make(data, box_size=4, border=1)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def logo_data_uri(logo_path: str | None) -> str | None:
    if not logo_path:
        return None
    base = Path(settings.UPLOAD_DIR).resolve()
    path = (base / logo_path).resolve()
    if base not in path.parents or not path.is_file():
        return None
    mime = {".png": "image/png", ".webp": "image/webp"}.get(path.suffix, "image/jpeg")
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()


def render_html(template: str, **ctx: Any) -> str:
    return _env.get_template(template).render(**ctx)


def html_to_pdf(html: str) -> bytes:
    try:
        from weasyprint import HTML  # import diferido: requiere librerías nativas
    except OSError as e:  # pragma: no cover - depende del sistema
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Generador de PDF no disponible en este servidor (faltan librerías Pango/Cairo)",
        ) from e
    return HTML(string=html, base_url=str(TEMPLATES)).write_pdf()


def render_texto_contrato(plantilla: str, valores: dict[str, str]) -> str:
    """Reemplaza {variables} de la plantilla editable sin ejecutar código (no usa format())."""
    out = plantilla
    for k, v in valores.items():
        out = out.replace("{" + k + "}", v)
    return out
