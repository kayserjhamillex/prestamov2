import uuid
from base64 import b64encode
from datetime import date, timedelta
from decimal import Decimal as D
from io import BytesIO

import pytest
from PIL import Image

from tests.conftest import login
from tests.test_fase1_api import _crear_usuario


@pytest.fixture()
def credito(client, admin_h):
    """Crédito de S/ 3000 a 26 cuotas desembolsado hoy (sin atraso)."""
    r = client.post("/api/v1/clientes", headers=admin_h,
                    json={"dni": "46215461", "nombres": "Pilar", "apellidos": "Rapri Vila", "celular": "986084156"})  # fmt: skip
    cli = r.json()
    r = client.post("/api/v1/creditos", headers=admin_h,
                    json={"cliente_id": cli["id"], "monto": "3000", "n_cuotas": 26,
                          "fecha_desembolso": date.today().isoformat()})  # fmt: skip
    assert r.status_code == 201, r.text
    return r.json()


def _pagar(client, h, credito_id, monto=None, **kw):
    body = {"credito_id": credito_id, "idempotency_key": uuid.uuid4().hex, **kw}
    if monto is not None:
        body["monto"] = str(monto)
    return client.post("/api/v1/pagos", headers=h, json=body)


def test_preview_no_guarda(client, admin_h, credito):
    r = client.post(
        "/api/v1/pagos/previsualizar", headers=admin_h, json={"credito_id": credito["id"], "monto": "200"}
    )
    assert r.status_code == 200, r.text
    p = r.json()
    assert D(p["interes"]) == D("23.20") and D(p["capital"]) == D(
        "176.80"
    )  # cuota 1 completa + parte de la 2
    assert [d["numero"] for d in p["detalle"]] == [1, 2]
    assert p["detalle"][0]["completo_cuota"] and not p["detalle"][1]["completo_cuota"]
    assert D(p["saldo_nuevo"]) == D("3100.00")
    assert client.get(f"/api/v1/creditos/{credito['id']}/pagos", headers=admin_h).json() == []


def test_pago_comprobante_correlativo_kardex(client, admin_h, credito):
    r = _pagar(client, admin_h, credito["id"], 127)
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["comprobante"] == "R001-00000001"
    assert D(p["saldo_anterior"]) == D("3300") and D(p["saldo_nuevo"]) == D("3173")
    assert p["cuotas_restantes"] == 25
    assert p["whatsapp_url"].startswith("https://wa.me/51986084156?text=")
    p2 = _pagar(client, admin_h, credito["id"], 127).json()
    assert p2["comprobante"] == "R001-00000002"
    k = client.get(f"/api/v1/creditos/{credito['id']}/kardex", headers=admin_h).json()
    assert [x["tipo"] for x in k] == ["DESEMBOLSO", "PAGO", "PAGO"]
    assert D(k[-1]["saldo"]) == D("3046")
    c = client.get(f"/api/v1/creditos/{credito['id']}", headers=admin_h).json()
    assert c["cuotas_pagadas"] == 2 and D(c["saldo"]) == D("3046")


def test_idempotencia_no_duplica(client, admin_h, credito):
    key = uuid.uuid4().hex
    body = {"credito_id": credito["id"], "monto": "127", "idempotency_key": key}
    r1 = client.post("/api/v1/pagos", headers=admin_h, json=body)
    r2 = client.post("/api/v1/pagos", headers=admin_h, json=body)
    assert r1.status_code == 201 and r2.status_code == 200
    assert r1.json()["id"] == r2.json()["id"]
    assert len(client.get(f"/api/v1/creditos/{credito['id']}/pagos", headers=admin_h).json()) == 1


def test_evidencia_de_pago_opcional_privada_e_idempotente(client, admin_h, credito):
    buffer = BytesIO()
    Image.new("RGB", (4, 4), "green").save(buffer, format="PNG")
    raw = buffer.getvalue()
    body = {
        "credito_id": credito["id"], "monto": "127", "idempotency_key": uuid.uuid4().hex,
        "evidencia_base64": b64encode(raw).decode("ascii"),
    }
    prefix = "/api/v1/pagos"
    invalid = client.post(prefix, headers=admin_h, json={**body, "evidencia_base64": "invalid!"})
    assert invalid.status_code == 422
    assert client.get(f"/api/v1/creditos/{credito['id']}/pagos", headers=admin_h).json() == []

    created = client.post(prefix, headers=admin_h, json=body)
    assert created.status_code == 201
    pago = created.json()
    assert pago["tiene_evidencia"] is True
    assert "evidencia_base64" not in pago
    retried = client.post(prefix, headers=admin_h, json={**body, "evidencia_base64": None})
    assert retried.status_code == 200 and retried.json()["id"] == pago["id"]
    assert retried.json()["tiene_evidencia"] is True

    path = f"{prefix}/{pago['id']}/evidencia"
    assert client.get(path).status_code == 401
    _crear_usuario(client, admin_h, "otro_cobrador", "COBRADOR")
    fuera_de_zona = login(client, "otro_cobrador", "Clave1234")
    assert client.get(path, headers=fuera_de_zona).status_code == 404
    out = client.get(path, headers=admin_h)
    assert out.status_code == 200
    assert out.headers["content-type"] == "image/png"
    assert out.headers["cache-control"] == "private, no-store"
    assert out.content == raw

    no_photo = _pagar(client, admin_h, credito["id"], 127)
    assert no_photo.status_code == 201 and no_photo.json()["tiene_evidencia"] is False
    assert client.get(f"{prefix}/{no_photo.json()['id']}/evidencia", headers=admin_h).status_code == 404


def test_transferencia_exige_operacion_y_pago_excedido(client, admin_h, credito):
    assert _pagar(client, admin_h, credito["id"], 50, medio="TRANSFERENCIA").status_code == 422
    assert (
        _pagar(client, admin_h, credito["id"], 50, medio="TRANSFERENCIA", num_operacion="123456").status_code
        == 201
    )
    assert _pagar(client, admin_h, credito["id"], 5000).status_code == 422


def test_cancelacion_total_cierra_credito(client, admin_h, credito):
    prev = client.post("/api/v1/pagos/previsualizar", headers=admin_h,
                       json={"credito_id": credito["id"], "cancelacion_total": True}).json()  # fmt: skip
    # recién desembolsado: ningún interés devengado → paga solo el capital
    assert D(prev["monto"]) == D("3000.00") and D(prev["descuento"]) == D("300.00")
    r = _pagar(client, admin_h, credito["id"], cancelacion_total=True)
    assert r.status_code == 201, r.text
    assert r.json()["tipo"] == "CANCELACION_TOTAL" and D(r.json()["saldo_nuevo"]) == 0
    c = client.get(f"/api/v1/creditos/{credito['id']}", headers=admin_h).json()
    assert c["estado"] == "CANCELADO"
    assert _pagar(client, admin_h, credito["id"], 10).status_code == 409


def test_pago_con_mora_y_condonacion(client, admin_h):
    cli = client.post("/api/v1/clientes", headers=admin_h,
                      json={"dni": "11112222", "nombres": "Ana", "apellidos": "Moroso Uno"}).json()  # fmt: skip
    # desembolso hace 10 días: varias cuotas vencidas
    desemb = (date.today() - timedelta(days=10)).isoformat()
    cr = client.post("/api/v1/creditos", headers=admin_h,
                     json={"cliente_id": cli["id"], "monto": "1000", "n_cuotas": 26, "fecha_desembolso": desemb}).json()  # fmt: skip
    d = client.get(f"/api/v1/creditos/{cr['id']}", headers=admin_h).json()
    mora = D(d["mora_pendiente"])
    assert d["estado"] == "EN_MORA" and mora > 0
    # el pago va primero a la mora
    p = _pagar(client, admin_h, cr["id"], 10).json()
    assert D(p["aplicado_mora"]) == min(mora, D("10"))
    # condonación: solo ADMIN, con motivo
    client.post("/api/v1/usuarios", headers=admin_h,
                json={"username": "caja", "nombre": "Caja", "rol": "CAJERO", "password": "Clave1234"})  # fmt: skip
    hc = login(client, "caja", "Clave1234")
    assert (
        client.post(
            f"/api/v1/creditos/{cr['id']}/condonar", headers=hc, json={"motivo": "Cliente enfermo"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/creditos/{cr['id']}/condonar", headers=admin_h, json={"motivo": "x"}
        ).status_code
        == 422
    )
    r = client.post(
        f"/api/v1/creditos/{cr['id']}/condonar", headers=admin_h, json={"motivo": "Cliente enfermo"}
    )
    assert r.status_code == 200, r.text
    assert D(client.get(f"/api/v1/creditos/{cr['id']}", headers=admin_h).json()["mora_pendiente"]) == 0
    tipos = [k["tipo"] for k in client.get(f"/api/v1/creditos/{cr['id']}/kardex", headers=admin_h).json()]
    assert "CONDONACION" in tipos


def test_anulacion_revierte_y_solo_ultimo(client, admin_h, credito):
    p1 = _pagar(client, admin_h, credito["id"], 200).json()
    p2 = _pagar(client, admin_h, credito["id"], 127).json()
    # no se puede anular el primero mientras el segundo esté vigente
    r = client.post(
        f"/api/v1/pagos/{p1['id']}/anular", headers=admin_h, json={"motivo": "Error de digitación"}
    )
    assert r.status_code == 409
    r = client.post(
        f"/api/v1/pagos/{p2['id']}/anular", headers=admin_h, json={"motivo": "Error de digitación"}
    )
    assert r.status_code == 200 and r.json()["anulado"] is True
    c = client.get(f"/api/v1/creditos/{credito['id']}", headers=admin_h).json()
    assert D(c["saldo"]) == D("3100.00")  # vuelve al saldo tras p1
    r = client.post(
        f"/api/v1/pagos/{p1['id']}/anular", headers=admin_h, json={"motivo": "Error de digitación"}
    )
    assert r.status_code == 200
    c = client.get(f"/api/v1/creditos/{credito['id']}", headers=admin_h).json()
    assert D(c["saldo"]) == D("3300.00") and c["cuotas_pagadas"] == 0
    assert all(q["estado"] == "PENDIENTE" for q in c["cuotas"])
    k = client.get(f"/api/v1/creditos/{credito['id']}/kardex", headers=admin_h).json()
    assert [x["tipo"] for x in k] == ["DESEMBOLSO", "PAGO", "PAGO", "ANULACION", "ANULACION"]
    assert D(k[-1]["saldo"]) == D("3300")
    # el pago anulado no se borra
    assert len(client.get(f"/api/v1/creditos/{credito['id']}/pagos", headers=admin_h).json()) == 2


def test_anular_cancelacion_reabre_credito(client, admin_h, credito):
    p = _pagar(client, admin_h, credito["id"], cancelacion_total=True).json()
    client.post(f"/api/v1/pagos/{p['id']}/anular", headers=admin_h, json={"motivo": "Cheque sin fondos"})
    c = client.get(f"/api/v1/creditos/{credito['id']}", headers=admin_h).json()
    assert c["estado"] == "VIGENTE" and D(c["saldo"]) == D("3300")


def test_anular_solo_admin(client, admin_h, credito):
    p = _pagar(client, admin_h, credito["id"], 127).json()
    client.post("/api/v1/usuarios", headers=admin_h,
                json={"username": "caja", "nombre": "Caja", "rol": "CAJERO", "password": "Clave1234"})  # fmt: skip
    hc = login(client, "caja", "Clave1234")
    assert (
        client.post(f"/api/v1/pagos/{p['id']}/anular", headers=hc, json={"motivo": "Error grave"}).status_code
        == 403
    )


def test_fecha_pago_offline(client, admin_h, credito):
    ayer = (date.today() - timedelta(days=1)).isoformat()
    futuro = (date.today() + timedelta(days=1)).isoformat()
    assert _pagar(client, admin_h, credito["id"], 50, fecha=futuro).status_code == 422
    r = _pagar(client, admin_h, credito["id"], 50, fecha=ayer)
    assert r.status_code == 201 and r.json()["fecha_corte"] == ayer


def test_comprobantes_html_y_publico(client, admin_h, credito):
    p = _pagar(client, admin_h, credito["id"], 254).json()
    for formato in ("ticket80", "ticket58", "a4"):
        r = client.get(
            f"/api/v1/pagos/{p['id']}/comprobante.html", headers=admin_h, params={"formato": formato}
        )
        assert r.status_code == 200
        assert "R001-00000001" in r.text and "S/ 254.00" in r.text and "46215461" in r.text
    pub = client.get(f"/api/v1/public/comprobante/{p['token_publico']}.html")
    assert pub.status_code == 200 and "*****461" in pub.text and "46215461" not in pub.text


def test_cobrador_cobra_solo_lo_suyo(client, admin_h, credito):
    z = client.post("/api/v1/config/zonas", headers=admin_h, json={"nombre": "Centro"}).json()
    client.post("/api/v1/usuarios", headers=admin_h,
                json={"username": "cob", "nombre": "Cob", "rol": "COBRADOR", "password": "Clave1234",
                      "zona_ids": [z["id"]]})  # fmt: skip
    h = login(client, "cob", "Clave1234")
    assert _pagar(client, h, credito["id"], 127).status_code == 404
    client.patch(f"/api/v1/clientes/{credito['cliente']['id']}", headers=admin_h, json={"zona_id": z["id"]})
    r = _pagar(client, h, credito["id"], 127)
    assert r.status_code == 201 and r.json()["cobrador"]["nombre"] == "Cob"
    # ANALISTA no cobra
    client.post("/api/v1/usuarios", headers=admin_h,
                json={"username": "ana", "nombre": "Ana", "rol": "ANALISTA", "password": "Clave1234"})  # fmt: skip
    assert _pagar(client, login(client, "ana", "Clave1234"), credito["id"], 127).status_code == 403


def test_auditoria_registra_pago_y_anulacion(client, admin_h, credito, db):
    from sqlalchemy import select

    from app.models import Auditoria

    p = _pagar(client, admin_h, credito["id"], 127).json()
    client.post(f"/api/v1/pagos/{p['id']}/anular", headers=admin_h, json={"motivo": "Prueba de auditoría"})
    db.expire_all()
    acciones = list(db.scalars(select(Auditoria.accion).where(Auditoria.entidad == "pago")))
    assert acciones == ["REGISTRAR_PAGO", "ANULAR_PAGO"]


@pytest.mark.skipif(not __import__("os").environ.get("TEST_DATABASE_URL"), reason="requiere PostgreSQL")
def test_concurrencia_for_update_no_cobra_dos_veces(client, admin_h, credito):
    """Dos cobros simultáneos de toda la deuda: el bloqueo de fila hace que solo uno pase."""
    from concurrent.futures import ThreadPoolExecutor

    def cobrar(_):
        return _pagar(client, admin_h, credito["id"], 3300).status_code

    with ThreadPoolExecutor(max_workers=2) as ex:
        codigos = sorted(ex.map(cobrar, range(2)))
    assert codigos == [201, 409] or codigos == [201, 422]
    pagos = client.get(f"/api/v1/creditos/{credito['id']}/pagos", headers=admin_h).json()
    assert len(pagos) == 1
