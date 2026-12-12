"""Tope de mora opcional (por cuota y por crédito), configurable desde Parámetros."""

import uuid
from datetime import date, timedelta
from decimal import Decimal as D

PARAM = "/api/v1/config/parametros"


def _credito_vencido(client, h, dias=40):
    cli = client.post("/api/v1/clientes", headers=h,
                      json={"dni": "40404040", "nombres": "Rosa", "apellidos": "Vencida Larga"}).json()  # fmt: skip
    desemb = (date.today() - timedelta(days=dias)).isoformat()
    r = client.post("/api/v1/creditos", headers=h,
                    json={"cliente_id": cli["id"], "monto": "1000", "n_cuotas": 26, "fecha_desembolso": desemb})  # fmt: skip
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _mora(client, h, cid):
    return D(client.get(f"/api/v1/creditos/{cid}", headers=h).json()["mora_pendiente"])


def test_sin_tope_por_defecto(client, admin_h):
    params = {p["clave"]: p["valor"] for p in client.get(PARAM, headers=admin_h).json()}
    assert params["tope_mora_cuota"] == "0" and params["tope_mora_credito"] == "0"
    cid = _credito_vencido(client, admin_h)
    assert _mora(client, admin_h, cid) > D("100")


def test_tope_por_credito_limita_cobro_y_documentos(client, admin_h):
    cid = _credito_vencido(client, admin_h)
    sin_tope = _mora(client, admin_h, cid)
    assert client.put(f"{PARAM}/tope_mora_credito", headers=admin_h, json={"valor": "60"}).status_code == 200
    assert _mora(client, admin_h, cid) == D("60.00") < sin_tope
    d = client.get(f"/api/v1/creditos/{cid}", headers=admin_h).json()
    assert sum(D(q["mora_pendiente"]) for q in d["cuotas"]) == D("60.00")
    # el pago aplica primero los 60 de mora y el resto a la cuota
    p = client.post("/api/v1/pagos", headers=admin_h,
                    json={"credito_id": cid, "monto": "100", "idempotency_key": uuid.uuid4().hex}).json()  # fmt: skip
    assert D(p["aplicado_mora"]) == D("60.00")
    assert _mora(client, admin_h, cid) == 0  # tope alcanzado: no genera más
    # cancelación: liquidación sin mora adicional
    liq = client.get(f"/api/v1/creditos/{cid}/liquidacion", headers=admin_h).json()
    assert D(liq["mora"]) == 0
    html = client.get(f"/api/v1/creditos/{cid}/contrato.html", headers=admin_h).text
    assert "en total por el crédito" in html
    assert (
        "en total por el crédito"
        in client.get(f"/api/v1/creditos/{cid}/cronograma.html", headers=admin_h).text
    )


def test_tope_por_cuota_y_condonacion(client, admin_h):
    cid = _credito_vencido(client, admin_h, dias=20)
    client.put(f"{PARAM}/tope_mora_cuota", headers=admin_h, json={"valor": "3"})
    d = client.get(f"/api/v1/creditos/{cid}", headers=admin_h).json()
    assert max(D(q["mora_pendiente"]) for q in d["cuotas"]) == D("3.00")
    total = _mora(client, admin_h, cid)
    r = client.post(
        f"/api/v1/creditos/{cid}/condonar", headers=admin_h, json={"monto": "4", "motivo": "Negociado"}
    )
    assert r.status_code == 200, r.text
    assert _mora(client, admin_h, cid) == total - D("4")


def test_valor_invalido_se_rechaza(client, admin_h):
    assert client.put(f"{PARAM}/tope_mora_cuota", headers=admin_h, json={"valor": "-5"}).status_code == 422
    assert client.put(f"{PARAM}/tope_mora_credito", headers=admin_h, json={"valor": "abc"}).status_code == 422
    assert client.put(f"{PARAM}/redondeo_modo", headers=admin_h, json={"valor": "XYZ"}).status_code == 422
    # la configuración sigue funcionando
    params = {p["clave"]: p["valor"] for p in client.get(PARAM, headers=admin_h).json()}
    assert params["tope_mora_cuota"] == "0" and params["redondeo_modo"] == "CEIL"
    cid = _credito_vencido(client, admin_h)
    assert client.get(f"/api/v1/creditos/{cid}", headers=admin_h).status_code == 200
