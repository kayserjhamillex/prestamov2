"""Exportación de un `Reporte` a JSON, Excel (openpyxl) y PDF (WeasyPrint)."""

from dataclasses import asdict
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy.orm import Session

from app.core.time import now
from app.models import Empresa
from app.services import pdf
from app.services.reportes.base import Reporte

VERDE = "14532D"
FORMATOS = {"money": "#,##0.00;[Red]-#,##0.00", "int": "#,##0", "pct": "0.00%", "fecha": "DD/MM/YYYY"}


def _plano(v: Any) -> Any:
    """Decimal → str (el dinero nunca viaja como float), fechas → ISO."""
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, date | datetime):
        return v.isoformat()
    if isinstance(v, dict):
        return {k: _plano(x) for k, x in v.items()}
    if isinstance(v, list | tuple):
        return [_plano(x) for x in v]
    return v


def to_json(r: Reporte) -> dict[str, Any]:
    return _plano(asdict(r))


def _nombre_hoja(titulo: str, usados: set[str]) -> str:
    base = "".join(ch for ch in titulo if ch not in "[]:*?/\\")[:28] or "Hoja"
    nombre, i = base, 2
    while nombre in usados:
        nombre, i = f"{base[:25]} {i}", i + 1
    usados.add(nombre)
    return nombre


def _valor(v: Any, tipo: str) -> Any:
    if v is None or v == "":
        return None
    if tipo in ("money", "pct") and not isinstance(v, int | float | Decimal):
        return v
    if tipo in ("money", "pct"):
        return float(v)  # openpyxl escribe Decimal como texto en algunas versiones
    return v


def to_excel(r: Reporte, empresa: str) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Resumen"
    usados = {"Resumen"}
    titulo_font = Font(bold=True, size=14, color=VERDE)
    head_fill = PatternFill("solid", fgColor=VERDE)
    head_font = Font(bold=True, color="FFFFFF")
    total_font = Font(bold=True)
    borde_total = Border(top=Side(style="thin"))

    ws["A1"] = empresa
    ws["A1"].font = Font(bold=True, color="57534E")
    ws["A2"] = r.titulo
    ws["A2"].font = titulo_font
    ws["A3"] = r.subtitulo
    ws["A4"] = f"Generado el {now():%d/%m/%Y %H:%M}"
    ws["A4"].font = Font(italic=True, color="78716C")
    fila = 6
    for k in r.kpis:
        ws.cell(fila, 1, k.label).font = Font(color="57534E")
        c = ws.cell(fila, 2, _valor(k.valor, k.tipo))
        c.font = Font(bold=True)
        if k.tipo in FORMATOS:
            c.number_format = FORMATOS[k.tipo]
        fila += 1
    if r.nota:
        ws.cell(fila + 1, 1, r.nota).alignment = Alignment(wrap_text=True, vertical="top")
        ws.merge_cells(start_row=fila + 1, start_column=1, end_row=fila + 1, end_column=6)
        ws.row_dimensions[fila + 1].height = 45
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 18

    for t in r.tablas:
        sh = wb.create_sheet(_nombre_hoja(t.titulo, usados))
        sh.append([t.titulo])
        sh["A1"].font = Font(bold=True, size=12, color=VERDE)
        sh.append([])
        sh.append([c.label for c in t.columnas])
        for i in range(1, len(t.columnas) + 1):
            cell = sh.cell(3, i)
            cell.fill, cell.font = head_fill, head_font
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        filas = list(t.filas) + ([t.totales] if t.totales else [])
        for n, f in enumerate(filas):
            sh.append([_valor(f.get(c.key), c.tipo) for c in t.columnas])
            es_total = t.totales is not None and n == len(filas) - 1
            for i, c in enumerate(t.columnas, start=1):
                cell = sh.cell(sh.max_row, i)
                if c.tipo in FORMATOS:
                    cell.number_format = FORMATOS[c.tipo]
                if es_total:
                    cell.font, cell.border = total_font, borde_total
        sh.freeze_panes = "A4"
        if t.filas:
            sh.auto_filter.ref = f"A3:{get_column_letter(len(t.columnas))}{3 + len(t.filas)}"
        for i, c in enumerate(t.columnas, start=1):
            largo = max([len(c.label)] + [len(str(f.get(c.key) or "")) for f in t.filas[:500]])
            sh.column_dimensions[get_column_letter(i)].width = min(max(10, largo + 2), 45)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _fmt(v: Any, tipo: str) -> str:
    if v is None or v == "":
        return ""
    if isinstance(v, str) and tipo in ("money", "pct", "int"):
        try:
            Decimal(v)
        except ArithmeticError:
            return v  # etiqueta (p. ej. "TOTAL") en una columna numérica
    if tipo == "money":
        return pdf._num(v)
    if tipo == "pct":
        return pdf._pct(v)
    if tipo == "int":
        return f"{int(v):,}"
    if tipo == "fecha" and isinstance(v, date | datetime):
        return v.strftime("%d/%m/%Y")
    return str(v)


def to_html(db: Session, r: Reporte) -> str:
    emp = db.get(Empresa, 1)
    ancho = max((len(t.columnas) for t in r.tablas), default=0)
    return pdf.render_html(
        "reporte.html",
        r=r,
        emp=emp,
        logo=pdf.logo_data_uri(emp.logo_path if emp else None),
        fmt=_fmt,
        horizontal=ancho > 7,
        generado=now(),
    )
