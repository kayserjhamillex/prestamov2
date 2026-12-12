"""Lee la configuración de BD y la convierte en tipos del dominio financiero."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import finance as fin
from app.models import Feriado, Parametro, TramoMora
from app.services.defaults import DEFAULT_PARAMS


def get_param(db: Session, clave: str) -> Any:
    p = db.get(Parametro, clave)
    return p.valor if p is not None else DEFAULT_PARAMS[clave][0]


@dataclass(frozen=True)
class ConfigFinanciera:
    tasa_base: Decimal
    cuotas_base: int
    paso: Decimal
    modo: fin.RoundMode
    tope_tea: Decimal
    anticipado_habilitado: bool
    anticipado_descuento: Decimal
    gracia: int
    tramos: tuple[fin.TramoMora, ...]
    tope_mora_cuota: Decimal | None
    tope_mora_credito: Decimal | None
    feriados: frozenset[date]
    sbs_rangos: dict[str, int]

    @property
    def mora(self) -> fin.PoliticaMora:
        return fin.PoliticaMora(self.tramos, self.gracia, self.tope_mora_cuota, self.tope_mora_credito)


def _tope(v: Any) -> Decimal | None:
    d = Decimal(str(v or "0"))
    if d < 0:
        raise ValueError("El tope de mora no puede ser negativo")
    return d if d > 0 else None


def load_config(db: Session) -> ConfigFinanciera:
    params = {p.clave: p.valor for p in db.scalars(select(Parametro))}

    def g(k: str) -> Any:
        return params.get(k, DEFAULT_PARAMS[k][0])

    tramos = tuple(
        fin.TramoMora(t.dias_desde, t.dias_hasta, t.monto_dia)
        for t in db.scalars(select(TramoMora).order_by(TramoMora.dias_desde))
    )
    return ConfigFinanciera(
        tasa_base=Decimal(str(g("tasa_base"))),
        cuotas_base=int(g("cuotas_base")),
        paso=Decimal(str(g("redondeo_paso"))),
        modo=fin.RoundMode(str(g("redondeo_modo"))),
        tope_tea=Decimal(str(g("tope_tea_referencial"))),
        anticipado_habilitado=bool(g("pago_anticipado_habilitado")),
        anticipado_descuento=Decimal(str(g("pago_anticipado_descuento"))),
        gracia=int(g("dias_gracia_mora")),
        tope_mora_cuota=_tope(g("tope_mora_cuota")),
        tope_mora_credito=_tope(g("tope_mora_credito")),
        tramos=tramos or fin.DEFAULT_TRAMOS,
        feriados=frozenset(db.scalars(select(Feriado.fecha))),
        sbs_rangos={k: int(v) for k, v in dict(g("sbs_rangos")).items()},
    )
