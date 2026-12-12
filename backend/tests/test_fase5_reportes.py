import hashlib
import hmac
import json
from datetime import date, timedelta
from decimal import Decimal as D
from io import BytesIO

import pytest
from openpyxl import load_workbook

from tests.conftest import login
from tests.test_fase1_api import _crear_usuario, _crear_zona
from tests.test_fase4_caja_ruta import _cliente, _credito, _pagar

API = "/api/v1"
HOY = date.today()


@pytest.fixture()
def escenario(client, admin_h):
    """A: S/ 3000 a 26 cuotas desembolsado hace 10 días (atrasado) con un pago de S/ 254.
    B: S/ 300 desembolsado hoy (al día). Ambos en la zona Centro del cobrador cobra1."""
    z = _crear_zona(client, admin_h, "Centro")
    cob = _crear_usuario(client, admin_h, "cobra1", "COBRADOR", [z["id"]])
    a = _credito(client, admin_h, _cliente(client, admin_h, "11111111", zona_id=z["id"])["id"],
                 desembolso=HOY - timedelta(days=10))  # fmt: skip
    b = _credito(client, admin_h, _cliente(client, admin_h, "22222222", zona_id=z["id"])["id"], monto="300")
    pago = _pagar(client, admin_h, a["id"], 254).json()
    return {"a": a, "b": b, "pago": pago, "zona": z, "cobrador": cob}


def _rep(client, h, clave, **params):
    r = client.get(f"{API}/reportes/{clave}", headers=h, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def _kpi(rep, label):
    return next(k["valor"] for k in rep["kpis"] if k["label"] == label)


def _tabla(rep, titulo):
    return next(t for t in rep["tablas"] if t["titulo"] == titulo)


def test_cartera(client, admin_h, escenario):
    r = _rep(client, admin_h, "cartera")
    assert _kpi(r, "Créditos") == 2
    assert D(_kpi(r, "Capital colocado")) == D("3300")
    a = client.get(f"{API}/creditos/{escenario['a']['id']}", headers=admin_h).json()
    b = client.get(f"{API}/creditos/{escenario['b']['id']}", headers=admin_h).json()
    # parte del pago fue a mora: el saldo baja solo por interés + capital aplicados
    p = escenario["pago"]
    aplicado = D(p["aplicado_interes"]) + D(p["aplicado_capital"])
    assert D(_kpi(r, "Saldo total")) == D(a["saldo"]) + D(b["saldo"]) == D("3630") - aplicado
    zona = _tabla(r, "Por zona")
    assert zona["filas"][0]["grupo"] == "CENTRO" and D(zona["totales"]["participacion"]) == D("1")
    assert len(_tabla(r, "Detalle de créditos")["filas"]) == 2


def test_morosidad_aging(client, admin_h, escenario):
    r = _rep(client, admin_h, "morosidad")
    a = client.get(f"{API}/creditos/{escenario['a']['id']}", headers=admin_h).json()
    assert a["dias_atraso"] > 0
    aging = _tabla(r, "Antigüedad de la deuda (aging)")
    assert sum(f["n"] for f in aging["filas"]) == 2
    al_dia = next(f for f in aging["filas"] if f["tramo"] == "Al día")
    assert al_dia["n"] == 1
    total_cap = D(_kpi(r, "Cartera (saldo capital)"))
    esperado = (D(a["saldo_capital"]) / total_cap).quantize(D("0.0001"))
    assert D(_kpi(r, "Mora %")) == esperado
    assert [f["codigo"] for f in _tabla(r, "Créditos con atraso")["filas"]] == [escenario["a"]["codigo"]]


def test_cobranza_programado_vs_cobrado(client, admin_h, escenario):
    desde = (HOY - timedelta(days=15)).isoformat()
    r = _rep(client, admin_h, "cobranza", desde=desde, hasta=HOY.isoformat())
    assert D(_kpi(r, "Cobrado")) == D("254")
    assert _kpi(r, "Pagos") == 1
    a = client.get(f"{API}/creditos/{escenario['a']['id']}", headers=admin_h).json()
    prog = sum(
        D(q["capital"]) + D(q["interes"]) for q in a["cuotas"] if q["fecha_vencimiento"] <= HOY.isoformat()
    )
    assert D(_kpi(r, "Programado")) == prog
    assert D(_kpi(r, "Efectividad")) == (D("254") / prog).quantize(D("0.0001"))


def test_proyeccion_7_dias(client, admin_h, escenario):
    r = _rep(client, admin_h, "proyeccion", dias=7)
    fin = (HOY + timedelta(days=7)).isoformat()
    total = D("0")
    for k in ("a", "b"):
        c = client.get(f"{API}/creditos/{escenario[k]['id']}", headers=admin_h).json()
        total += sum(D(q["saldo"]) for q in c["cuotas"] if HOY.isoformat() < q["fecha_vencimiento"] <= fin)
    assert D(_kpi(r, "Por vencer en 7 días")) == total
    filas = _tabla(r, "Por día")["filas"]
    assert D(filas[-1]["acumulado"]) == total


def test_colocaciones_y_rentabilidad(client, admin_h, escenario):
    desde = (HOY - timedelta(days=15)).isoformat()
    r = _rep(client, admin_h, "colocaciones", desde=desde)
    assert _kpi(r, "Créditos") == 2 and _kpi(r, "Clientes nuevos") == 2 and _kpi(r, "Renovaciones") == 0
    assert D(_kpi(r, "Capital colocado")) == D("3300")
    rent = _rep(client, admin_h, "rentabilidad", desde=desde)
    p = escenario["pago"]
    assert D(_kpi(rent, "Interés cobrado")) == D(p["aplicado_interes"])
    assert D(_kpi(rent, "Mora cobrada")) == D(p["aplicado_mora"])
    assert D(_kpi(rent, "Resultado")) == D(p["aplicado_interes"]) + D(p["aplicado_mora"])


def test_ranking_y_productividad(client, admin_h, escenario):
    r = _rep(client, admin_h, "ranking")
    peores = _tabla(r, "Peores pagadores")["filas"]
    assert len(peores) == 1 and peores[0]["vencidas"] >= 5 and peores[0]["renovar"] == ""
    p = _rep(client, admin_h, "productividad", desde=(HOY - timedelta(days=3)).isoformat())
    fila = next(f for f in _tabla(p, "Por cobrador")["filas"] if f["cobrador"] == "Administrador")
    assert D(fila["cobrado"]) == D("254") and fila["pagos"] == 1


def test_exportaciones(client, admin_h, escenario):
    r = client.get(f"{API}/reportes/cartera", headers=admin_h, params={"formato": "xlsx"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/vnd.openxmlformats")
    wb = load_workbook(BytesIO(r.content))
    assert wb.sheetnames == ["Resumen", "Por zona", "Por cobrador", "Detalle de créditos"]
    ws = wb["Detalle de créditos"]
    assert ws["A3"].value == "Código" and ws.max_row == 3 + 2 + 1  # encabezado + 2 filas + total
    html = client.get(f"{API}/reportes/morosidad", headers=admin_h, params={"formato": "html"})
    assert html.status_code == 200 and "MOROSIDAD" in html.text and "Antigüedad" in html.text


def test_estado_cuenta(client, admin_h, escenario):
    cli = escenario["a"]["cliente"]["id"]
    r = client.get(f"{API}/reportes/cliente/{cli}", headers=admin_h).json()
    assert _kpi(r, "Créditos activos") == 1
    assert [t["titulo"] for t in r["tablas"]] == [
        "Créditos",
        f"Cronograma {escenario['a']['codigo']}",
        "Pagos",
    ]
    x = client.get(f"{API}/reportes/cliente/{cli}", headers=admin_h, params={"formato": "xlsx"})
    assert x.status_code == 200
    h = client.get(f"{API}/reportes/cliente/{cli}", headers=admin_h, params={"formato": "html"})
    assert h.status_code == 200 and "TOTAL" in h.text


def test_permisos_y_alcance_cobrador(client, admin_h, escenario):
    h = login(client, "cobra1", "Clave1234")
    assert client.get(f"{API}/reportes/rentabilidad", headers=h).status_code == 403
    claves = {r["clave"] for r in client.get(f"{API}/reportes/catalogo", headers=h).json()}
    assert "rentabilidad" not in claves and "cartera" in claves
    # el cobrador no tiene créditos asignados a su nombre: forzar_alcance filtra por responsable
    assert _kpi(_rep(client, h, "cartera"), "Créditos") == 0
    assert client.get(f"{API}/reportes/inexistente", headers=admin_h).status_code == 404
    r = client.get(
        f"{API}/reportes/cobranza", headers=admin_h, params={"desde": "2026-12-10", "hasta": "2026-12-01"}
    )
    assert r.status_code == 422


def test_dashboard(client, admin_h, escenario):
    d = client.get(f"{API}/reportes/dashboard", headers=admin_h).json()
    k = d["kpis"]
    assert k["creditos_activos"] == 2 and D(k["cobrado_hoy"]) == D("254")
    assert len(d["cobranza_30d"]) == 30 and len(d["colocacion_12m"]) == 12 and len(d["aging"]) == 6
    assert D(d["colocacion_12m"][-1]["capital"]) >= D("300")
    assert d["alertas"]["ATRASO"] == 1


def test_alertas_link_y_webhook(client, admin_h, escenario, monkeypatch):
    data = client.get(f"{API}/alertas", headers=admin_h).json()
    assert data["webhook"] is False
    atraso = data["alertas"]["ATRASO"]
    assert len(atraso) == 1 and atraso[0]["credito_id"] == escenario["a"]["id"]
    assert atraso[0]["whatsapp_url"].startswith("https://wa.me/51986084156?text=")
    assert "días de atraso" in atraso[0]["mensaje"] and atraso[0]["recordado_hoy"] is False
    body = {"tipo": "ATRASO", "credito_ids": [escenario["a"]["id"]]}
    assert client.post(f"{API}/alertas/enviar", headers=admin_h, json=body).status_code == 409  # sin webhook
    assert client.post(f"{API}/alertas/registrar", headers=admin_h, json=body).status_code == 204
    assert (
        client.get(f"{API}/alertas", headers=admin_h).json()["alertas"]["ATRASO"][0]["recordado_hoy"] is True
    )

    from app.core.config import settings
    from app.services import alertas

    capturado = {}

    class Resp:
        status_code = 200

    def fake_post(url, content, headers, timeout, follow_redirects):
        capturado.update(url=url, content=content, headers=headers)
        return Resp()

    monkeypatch.setattr(alertas.httpx, "post", fake_post)
    monkeypatch.setattr(settings, "WEBHOOK_SECRET", "s3cr3t")
    r = client.put(f"{API}/config/parametros/whatsapp_webhook_url", headers=admin_h,
                   json={"valor": "https://n8n.example.test/webhook/cobranza"})  # fmt: skip
    assert r.status_code == 200, r.text
    r = client.post(f"{API}/alertas/enviar", headers=admin_h, json=body)
    assert r.status_code == 200 and r.json()["enviados"] == 1
    firma = "sha256=" + hmac.new(b"s3cr3t", capturado["content"], hashlib.sha256).hexdigest()
    assert capturado["headers"]["X-CrediDiario-Signature"] == firma
    payload = json.loads(capturado["content"])
    assert payload["mensajes"][0]["telefono"] == "51986084156" and payload["mensajes"][0]["tipo"] == "ATRASO"
    # un cobrador no puede disparar envíos masivos
    h = login(client, "cobra1", "Clave1234")
    assert client.post(f"{API}/alertas/enviar", headers=h, json=body).status_code == 403
