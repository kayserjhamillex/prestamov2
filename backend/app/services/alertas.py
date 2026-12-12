"""Alertas de cobranza y recordatorios (links wa.me o webhook firmado para N8N / WhatsApp Cloud API)."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal, Protocol
from urllib.parse import quote, urlparse

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.time import TZ, today
from app.models import Empresa, Notificacion, Usuario
from app.services import ruta as ruta_svc
from app.services.config_loader import get_param, load_config
from app.services.reportes.base import (
    ACTIVOS,
    Filtros,
    creditos_base,
    nombres_usuarios,
    responsable_nombre,
    zona_nombre,
)

log = logging.getLogger(__name__)
TipoAlerta = Literal["VENCE_HOY", "ATRASO", "RENOVACION"]
PLANTILLA = {
    "VENCE_HOY": "plantilla_vence_hoy",
    "ATRASO": "plantilla_atraso",
    "RENOVACION": "plantilla_renovacion",
}


class _Seguro(dict):
    def __missing__(self, key: str) -> str:  # variable desconocida en la plantilla: se deja tal cual
        return "{" + key + "}"


def telefono_pe(cel: str | None) -> str | None:
    digitos = "".join(ch for ch in (cel or "") if ch.isdigit())
    if len(digitos) == 9 and digitos.startswith("9"):
        return "51" + digitos
    if len(digitos) == 11 and digitos.startswith("519"):
        return digitos
    return None


@dataclass
class Alerta:
    tipo: TipoAlerta
    credito_id: int
    codigo: str | None
    cliente_id: int
    cliente: str
    celular: str | None
    zona: str
    cobrador: str
    monto: Decimal
    dias_atraso: int
    cuotas_pendientes: int
    mensaje: str
    whatsapp_url: str | None
    recordado_hoy: bool = False


def calcular(db: Session, user: Usuario, f: Filtros) -> dict[str, list[Alerta]]:
    hoy = today()
    cfg = load_config(db)
    dias_min = int(get_param(db, "alerta_atraso_dias"))
    max_cuotas = int(get_param(db, "alerta_por_terminar_cuotas"))
    emp = db.get(Empresa, 1)
    empresa = (emp.nombre_comercial or emp.razon_social) if emp else ""
    plantillas = {t: str(get_param(db, k)) for t, k in PLANTILLA.items()}
    nombres = nombres_usuarios(db)
    inicio_dia = datetime.combine(hoy, datetime.min.time(), tzinfo=TZ).astimezone(UTC)
    recordados = {
        (cid, tipo)
        for cid, tipo in db.execute(
            select(Notificacion.credito_id, Notificacion.tipo).where(
                Notificacion.fecha >= inicio_dia, Notificacion.estado != "ERROR"
            )
        )
    }
    out: dict[str, list[Alerta]] = {"VENCE_HOY": [], "ATRASO": [], "RENOVACION": []}
    for c in creditos_base(db, user, f, estados=ACTIVOS):
        pendientes = [q for q in c.cuotas if q.saldo > 0]
        vencido, mora, _ = ruta_svc.monto_vencido(c, hoy, cfg)
        cuota_hoy = next((q for q in pendientes if q.fecha_vencimiento == hoy), None)
        candidatos: list[tuple[TipoAlerta, Decimal]] = []
        if cuota_hoy is not None and c.dias_atraso == 0:
            candidatos.append(("VENCE_HOY", cuota_hoy.saldo))
        if c.dias_atraso > dias_min:
            candidatos.append(("ATRASO", vencido + mora))
        if 0 < len(pendientes) <= max_cuotas and c.dias_atraso == 0:
            candidatos.append(("RENOVACION", sum((q.saldo for q in pendientes), Decimal("0"))))
        for tipo, monto in candidatos:
            datos = _Seguro(cliente=c.cliente.nombres.split(" ")[0].title(), monto=f"S/ {monto:,.2f}", codigo=c.codigo,
                            dias=c.dias_atraso, cuotas=len(pendientes), empresa=empresa)  # fmt: skip
            mensaje = plantillas[tipo].format_map(datos)
            tel = telefono_pe(c.cliente.celular)
            out[tipo].append(
                Alerta(
                    tipo=tipo,
                    credito_id=c.id,
                    codigo=c.codigo,
                    cliente_id=c.cliente_id,
                    cliente=c.cliente.nombre_completo,
                    celular=c.cliente.celular,
                    zona=zona_nombre(c),
                    cobrador=responsable_nombre(c, nombres),
                    monto=monto,
                    dias_atraso=c.dias_atraso,
                    cuotas_pendientes=len(pendientes),
                    mensaje=mensaje,
                    whatsapp_url=f"https://wa.me/{tel}?text={quote(mensaje)}" if tel else None,
                    recordado_hoy=(c.id, tipo) in recordados,
                )  # fmt: skip
            )
    out["ATRASO"].sort(key=lambda a: -a.dias_atraso)
    return out


# --------------------------------------------------------------------------- canales de envío
class Canal(Protocol):
    nombre: str

    def enviar(self, alertas: list[Alerta]) -> tuple[bool, str]: ...


class WebhookCanal:
    """POST JSON firmado (HMAC-SHA256) a un webhook: N8N, Make o un puente a WhatsApp Cloud API."""

    nombre = "WEBHOOK"

    def __init__(self, url: str, secreto: str, timeout: float = 10.0) -> None:
        self.url, self.secreto, self.timeout = url, secreto, timeout

    def payload(self, alertas: list[Alerta]) -> bytes:
        cuerpo = {
            "evento": "recordatorios",
            "enviado_at": datetime.now(UTC).isoformat(),
            "mensajes": [
                {"tipo": a.tipo, "telefono": telefono_pe(a.celular), "mensaje": a.mensaje, "cliente": a.cliente,
                 "credito": a.codigo, "monto": str(a.monto), "dias_atraso": a.dias_atraso}
                for a in alertas
            ],
        }  # fmt: skip
        return json.dumps(cuerpo, ensure_ascii=False).encode()

    def enviar(self, alertas: list[Alerta]) -> tuple[bool, str]:
        body = self.payload(alertas)
        headers = {"Content-Type": "application/json", "User-Agent": "CrediDiario-Webhook/1.0"}
        if self.secreto:
            headers["X-CrediDiario-Signature"] = (
                "sha256=" + hmac.new(self.secreto.encode(), body, hashlib.sha256).hexdigest()
            )
        try:
            r = httpx.post(
                self.url, content=body, headers=headers, timeout=self.timeout, follow_redirects=False
            )
        except httpx.HTTPError as e:
            log.warning("Webhook de recordatorios falló: %s", e)
            return False, f"Sin respuesta del webhook: {type(e).__name__}"
        if r.status_code >= 300:
            return False, f"El webhook respondió {r.status_code}"
        return True, f"Webhook {r.status_code}"


def canal_configurado(db: Session) -> Canal | None:
    url = str(get_param(db, "whatsapp_webhook_url") or "").strip()
    if not url:
        return None
    if urlparse(url).scheme not in ("http", "https"):
        raise ValueError("La URL del webhook debe empezar con http:// o https://")
    return WebhookCanal(url, settings.WEBHOOK_SECRET)


def registrar(
    db: Session, alertas: list[Alerta], canal: str, estado: str, user: Usuario, detalle: str | None = None
):
    for a in alertas:
        db.add(Notificacion(credito_id=a.credito_id, tipo=a.tipo, canal=canal, estado=estado,
                            telefono=telefono_pe(a.celular), mensaje=a.mensaje[:1000],
                            detalle=(detalle or "")[:500] or None, usuario_id=user.id))  # fmt: skip


def resumen_conteos(alertas: dict[str, list[Alerta]]) -> dict[str, int]:
    return {k: len(v) for k, v in alertas.items()}


def historial(db: Session, credito_id: int) -> list[Notificacion]:
    return list(
        db.scalars(
            select(Notificacion).where(Notificacion.credito_id == credito_id).order_by(Notificacion.id.desc())
        )
    )
