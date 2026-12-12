"""Estructura común de reportes: un reporte = KPIs + tablas con columnas tipadas.

Un único renderizador produce JSON (pantalla), PDF y Excel a partir de esta estructura.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import Select, select
from sqlalchemy.orm import Session, selectinload

from app.api.v1.creditos import scope_creditos
from app.models import Cliente, Credito, Rol, Usuario, Zona
from app.services import creditos as csvc

Tipo = Literal["texto", "money", "int", "pct", "fecha"]
ZERO = Decimal("0")


@dataclass
class Col:
    key: str
    label: str
    tipo: Tipo = "texto"
    total: bool = False  # sumar en la fila de totales


@dataclass
class Tabla:
    titulo: str
    columnas: list[Col]
    filas: list[dict[str, Any]]
    totales: dict[str, Any] | None = None

    def calcular_totales(self, etiqueta: str = "TOTAL", **extra: Any) -> Tabla:
        if not any(c.total for c in self.columnas):
            return self
        tot: dict[str, Any] = {self.columnas[0].key: etiqueta}
        for c in self.columnas:
            if c.total:
                tot[c.key] = sum((Decimal(str(f.get(c.key) or 0)) for f in self.filas), ZERO)
        tot.update(extra)
        self.totales = tot
        return self


@dataclass
class Kpi:
    label: str
    valor: Any
    tipo: Tipo = "money"
    tono: Literal["red", "green"] | None = None


@dataclass
class Reporte:
    clave: str
    titulo: str
    subtitulo: str
    kpis: list[Kpi] = field(default_factory=list)
    tablas: list[Tabla] = field(default_factory=list)
    nota: str | None = None


@dataclass
class Filtros:
    desde: date
    hasta: date
    cobrador_id: int | None = None
    zona_id: int | None = None
    estado: str | None = None
    dias: int = 7
    limite: int = 20

    def texto(self, db: Session, fechas: bool = True) -> str:
        partes = []
        if fechas:
            partes.append(
                f"Del {self.desde:%d/%m/%Y} al {self.hasta:%d/%m/%Y}"
                if self.desde != self.hasta
                else f"Fecha {self.desde:%d/%m/%Y}"
            )
        if self.cobrador_id:
            u = db.get(Usuario, self.cobrador_id)
            partes.append(f"Cobrador: {u.nombre if u else self.cobrador_id}")
        if self.zona_id:
            z = db.get(Zona, self.zona_id)
            partes.append(f"Zona: {z.nombre if z else self.zona_id}")
        if self.estado:
            partes.append(f"Estado: {self.estado}")
        return " · ".join(partes) or "Sin filtros"


def pct(a: Decimal | int, b: Decimal | int) -> Decimal:
    return (Decimal(a) / Decimal(b)).quantize(Decimal("0.0001")) if b else ZERO


def responsable_id(c: Credito) -> int | None:
    """Cobrador responsable del crédito: el asignado al crédito o, si no, el del cliente."""
    return c.cobrador_id or c.cliente.cobrador_id


def responsable_nombre(c: Credito, nombres: dict[int, str]) -> str:
    rid = responsable_id(c)
    return nombres.get(rid, "Sin asignar") if rid else "Sin asignar"


def zona_nombre(c: Credito) -> str:
    return c.cliente.zona.nombre if c.cliente.zona else "Sin zona"


def nombres_usuarios(db: Session) -> dict[int, str]:
    return {u.id: u.nombre for u in db.scalars(select(Usuario))}


def creditos_base(
    db: Session, user: Usuario, f: Filtros, *, estados=None, con_cuotas: bool = True
) -> list[Credito]:
    """Créditos visibles para el usuario con filtros de zona, cobrador y estado aplicados."""
    stmt: Select = scope_creditos(select(Credito), user).join(Cliente, Cliente.id == Credito.cliente_id)
    if estados is not None:
        stmt = stmt.where(Credito.estado.in_(list(estados)))
    if f.estado:
        stmt = stmt.where(Credito.estado == f.estado)
    if f.zona_id:
        stmt = stmt.where(Cliente.zona_id == f.zona_id)
    if con_cuotas:
        stmt = stmt.options(selectinload(Credito.cuotas))
    creditos = list(db.scalars(stmt.order_by(Credito.id)).unique())
    if f.cobrador_id:
        creditos = [c for c in creditos if responsable_id(c) == f.cobrador_id]
    return creditos


def forzar_alcance(user: Usuario, f: Filtros) -> Filtros:
    """El cobrador solo ve lo suyo (además de scope_creditos por zonas)."""
    if user.rol == Rol.COBRADOR:
        f.cobrador_id = user.id
    return f


ACTIVOS = csvc.ACTIVOS
