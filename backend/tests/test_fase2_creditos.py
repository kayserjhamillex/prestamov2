from datetime import date
from decimal import Decimal as D

from tests.conftest import login


def _cliente(client, h, dni="12345678"):
    r = client.post("/api/v1/clientes", headers=h,
                    json={"dni": dni, "nombres": "Pilar", "apellidos": "Rapri Vila", "celular": "986084156"})  # fmt: skip
    assert r.status_code == 201, r.text
    return r.json()


def _credito(client, h, cliente_id, **kw):
    body = {"cliente_id": cliente_id, "monto": "3000", "n_cuotas": 26, "frecuencia": "DIARIO",
            "fecha_desembolso": "2026-09-30", **kw}  # fmt: skip
    r = client.post("/api/v1/creditos", headers=h, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_simulador_caso_excel(client, admin_h):
    r = client.post("/api/v1/creditos/simular", headers=admin_h,
                    json={"monto": "3000", "n_cuotas": 26, "fecha_desembolso": "2026-09-30"})  # fmt: skip
    assert r.status_code == 200, r.text
    s = r.json()
    assert D(s["cuota"]) == D("127") and D(s["ultima_cuota"]) == D("125")
    assert D(s["total_pagar"]) == D("3300") and D(s["interes_total"]) == D("300")
    assert s["fecha_primera_cuota"] == "2026-10-01"
    assert s["cronograma"][3]["fecha"] == "2026-10-05"  # salta domingo 04/10
    assert D(s["cronograma"][-1]["saldo"]) == 0
    assert D(s["tea"]) > D(s["tem"]) > 0
    assert s["supera_tope_tea"] is True  # TEA ~ 900 % > tope 300 %


def test_simulador_plazo_inexistente(client, admin_h):
    r = client.post("/api/v1/creditos/simular", headers=admin_h, json={"monto": "1000", "n_cuotas": 27})
    assert r.status_code == 422


def test_tasa_personalizada_solo_admin(client, admin_h):
    client.post("/api/v1/usuarios", headers=admin_h,
                json={"username": "caja", "nombre": "Caja", "rol": "CAJERO", "password": "Clave1234"})  # fmt: skip
    h = login(client, "caja", "Clave1234")
    body = {"monto": "1000", "n_cuotas": 26, "tasa_total": "0.05"}
    assert client.post("/api/v1/creditos/simular", headers=h, json=body).status_code == 403
    assert client.post("/api/v1/creditos/simular", headers=admin_h, json=body).status_code == 200


def test_crear_credito_genera_cronograma_y_kardex(client, admin_h):
    cli = _cliente(client, admin_h)
    c = _credito(client, admin_h, cli["id"])
    assert c["codigo"] == f"CR26-{c['id']:06d}"
    assert len(c["cuotas"]) == 26 and D(c["saldo"]) == D("3300")
    assert D(c["monto_entregado"]) == D("3000")
    k = client.get(f"/api/v1/creditos/{c['id']}/kardex", headers=admin_h).json()
    assert k[0]["tipo"] == "DESEMBOLSO" and D(k[0]["saldo"]) == D("3300")
    lista = client.get("/api/v1/creditos", headers=admin_h, params={"q": "rapri"}).json()
    assert lista["total"] == 1
    hist = client.get(f"/api/v1/clientes/{cli['id']}/creditos", headers=admin_h).json()
    assert len(hist) == 1


def test_estado_en_mora_y_calificacion(client, admin_h):
    cli = _cliente(client, admin_h)
    c = _credito(client, admin_h, cli["id"], fecha_desembolso="2026-01-05")
    d = client.get(f"/api/v1/creditos/{c['id']}", headers=admin_h).json()
    # hoy (2026-12) ya pasó la fecha final con saldo → VENCIDO
    assert d["estado"] == "VENCIDO" and d["dias_atraso"] > 120
    assert D(d["mora_pendiente"]) > 0
    assert client.get(f"/api/v1/clientes/{cli['id']}", headers=admin_h).json()["calificacion"] == "PERDIDA"


def test_cliente_en_lista_negra_no_recibe_credito(client, admin_h):
    cli = _cliente(client, admin_h)
    client.put(f"/api/v1/clientes/{cli['id']}/lista-negra", headers=admin_h,
               json={"lista_negra": True, "motivo": "Fraude"})  # fmt: skip
    r = client.post("/api/v1/creditos", headers=admin_h,
                    json={"cliente_id": cli["id"], "monto": "500", "n_cuotas": 26})  # fmt: skip
    assert r.status_code == 409


def test_transferencia_exige_operacion(client, admin_h):
    cli = _cliente(client, admin_h)
    r = client.post("/api/v1/creditos", headers=admin_h,
                    json={"cliente_id": cli["id"], "monto": "500", "n_cuotas": 26,
                          "medio_desembolso": "TRANSFERENCIA"})  # fmt: skip
    assert r.status_code == 422


def test_renovacion_cancela_saldo_anterior(client, admin_h):
    cli = _cliente(client, admin_h)
    hoy = date.today().isoformat()
    viejo = _credito(client, admin_h, cli["id"], monto="1000", fecha_desembolso=hoy)
    liq = client.get(f"/api/v1/creditos/{viejo['id']}/liquidacion", headers=admin_h).json()
    # recién desembolsado: todo el interés es no devengado y se descuenta al 100 %
    assert D(liq["total"]) == D("1000.00") and D(liq["descuento"]) == D("100.00")
    nuevo = _credito(client, admin_h, cli["id"], monto="3000", fecha_desembolso=hoy,
                     credito_origen_id=viejo["id"])  # fmt: skip
    assert D(nuevo["saldo_refinanciado"]) == D("1000.00")
    assert D(nuevo["monto_entregado"]) == D("2000.00")
    assert nuevo["credito_origen_id"] == viejo["id"]
    v = client.get(f"/api/v1/creditos/{viejo['id']}", headers=admin_h).json()
    assert v["estado"] == "REFINANCIADO" and D(v["saldo"]) == 0
    tipos = [k["tipo"] for k in client.get(f"/api/v1/creditos/{viejo['id']}/kardex", headers=admin_h).json()]
    assert tipos == ["DESEMBOLSO", "DESCUENTO", "REFINANCIACION"]
    # no se puede renovar dos veces el mismo
    r = client.post("/api/v1/creditos", headers=admin_h,
                    json={"cliente_id": cli["id"], "monto": "3000", "n_cuotas": 26,
                          "credito_origen_id": viejo["id"]})  # fmt: skip
    assert r.status_code == 409


def test_renovacion_monto_insuficiente(client, admin_h):
    cli = _cliente(client, admin_h)
    viejo = _credito(client, admin_h, cli["id"], monto="3000")
    r = client.post("/api/v1/creditos", headers=admin_h,
                    json={"cliente_id": cli["id"], "monto": "500", "n_cuotas": 26,
                          "credito_origen_id": viejo["id"]})  # fmt: skip
    assert r.status_code == 422


def test_castigo_solo_admin_con_motivo(client, admin_h):
    cli = _cliente(client, admin_h)
    c = _credito(client, admin_h, cli["id"])
    r = client.post(f"/api/v1/creditos/{c['id']}/castigar", headers=admin_h, json={"motivo": "Inubicable"})
    assert r.status_code == 200 and r.json()["estado"] == "CASTIGADO"


def test_documentos_html_y_verificacion_publica(client, admin_h):
    cli = _cliente(client, admin_h)
    c = _credito(client, admin_h, cli["id"])
    r = client.get(f"/api/v1/creditos/{c['id']}/cronograma.html", headers=admin_h)
    assert r.status_code == 200
    assert "CRONOGRAMA DE PAGOS" in r.text and "RAPRI VILA PILAR" in r.text and "3,300.00" in r.text
    r = client.get(f"/api/v1/creditos/{c['id']}/contrato.html", headers=admin_h)
    assert r.status_code == 200 and "PAGARÉ" in r.text and "S/ 3,000.00" in r.text
    v = client.get(f"/api/v1/public/verificar/credito/{c['token_publico']}")
    assert v.status_code == 200 and v.json()["cliente"] == "RAPRI V. P."
    assert client.get("/api/v1/public/verificar/credito/" + "0" * 32).status_code == 404


def test_cobrador_no_ve_creditos_ajenos(client, admin_h):
    cli = _cliente(client, admin_h)
    c = _credito(client, admin_h, cli["id"])
    client.post("/api/v1/usuarios", headers=admin_h,
                json={"username": "cob", "nombre": "Cob", "rol": "COBRADOR", "password": "Clave1234"})  # fmt: skip
    h = login(client, "cob", "Clave1234")
    assert client.get(f"/api/v1/creditos/{c['id']}", headers=h).status_code == 404
    assert client.get("/api/v1/creditos", headers=h).json()["total"] == 0
    assert client.post("/api/v1/creditos", headers=h,
                       json={"cliente_id": cli["id"], "monto": "100", "n_cuotas": 26}).status_code == 403  # fmt: skip
