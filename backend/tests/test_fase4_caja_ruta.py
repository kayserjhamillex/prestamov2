import uuid
from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from tests.conftest import login
from tests.test_fase1_api import _crear_usuario, _crear_zona

API = "/api/v1"


def _cliente(client, h, dni="46215461", **kw):
    r = client.post(f"{API}/clientes", headers=h,
                    json={"dni": dni, "nombres": "Pilar", "apellidos": f"Rapri {dni[-2:]}", "celular": "986084156", **kw})  # fmt: skip
    assert r.status_code == 201, r.text
    return r.json()


def _credito(client, h, cliente_id, desembolso: date | None = None, monto="3000"):
    r = client.post(f"{API}/creditos", headers=h,
                    json={"cliente_id": cliente_id, "monto": monto, "n_cuotas": 26,
                          "fecha_desembolso": (desembolso or date.today()).isoformat()})  # fmt: skip
    assert r.status_code == 201, r.text
    return r.json()


def _pagar(client, h, credito_id, monto, **kw):
    body = {"credito_id": credito_id, "monto": str(monto), "idempotency_key": uuid.uuid4().hex, **kw}
    return client.post(f"{API}/pagos", headers=h, json=body)


def _abrir(client, h, inicial="500"):
    r = client.post(f"{API}/caja/abrir", headers=h, json={"monto_inicial": inicial})
    assert r.status_code == 201, r.text
    return r.json()


def _actual(client, h):
    return client.get(f"{API}/caja/actual", headers=h).json()


@pytest.fixture()
def cobrador(client, admin_h):
    z = _crear_zona(client, admin_h, "Centro")
    _crear_usuario(client, admin_h, "cobra1", "COBRADOR", [z["id"]])
    return {"zona": z, "h": login(client, "cobra1", "Clave1234")}


# ------------------------------------------------------------------ caja
def test_apertura_unica_y_resumen(client, admin_h):
    s = _abrir(client, admin_h)
    assert s["estado"] == "ABIERTA" and D(s["resumen"]["esperado"]["EFECTIVO"]) == D("500")
    r = client.post(f"{API}/caja/abrir", headers=admin_h, json={"monto_inicial": "0"})
    assert r.status_code == 409


def test_desembolso_y_cobro_entran_a_caja(client, admin_h):
    _abrir(client, admin_h, "5000")
    cli = _cliente(client, admin_h)
    cr = _credito(client, admin_h, cli["id"])
    _pagar(client, admin_h, cr["id"], 127)
    _pagar(client, admin_h, cr["id"], 50, medio="YAPE")
    esp = _actual(client, admin_h)["sesion"]["resumen"]["esperado"]
    assert D(esp["EFECTIVO"]) == D("5000") - D("3000") + D("127")
    assert D(esp["YAPE"]) == D("50")


def test_cobro_sin_caja_queda_pendiente_y_se_adopta(client, admin_h, cobrador):
    cli = _cliente(client, admin_h, zona_id=cobrador["zona"]["id"])
    cr = _credito(client, admin_h, cli["id"])
    h = cobrador["h"]
    assert _pagar(client, h, cr["id"], 127).status_code == 201
    a = _actual(client, h)
    assert a["sesion"] is None and a["pendientes"] == 1 and D(a["pendientes_monto"]) == D("127")
    s = _abrir(client, h, "0")
    assert D(s["resumen"]["esperado"]["EFECTIVO"]) == D("127")
    assert _actual(client, h)["pendientes"] == 0
    pago = client.get(f"{API}/creditos/{cr['id']}/pagos", headers=admin_h).json()[0]
    assert client.get(f"{API}/pagos/{pago['id']}", headers=admin_h).status_code == 200


def test_anulacion_revierte_en_caja(client, admin_h):
    _abrir(client, admin_h, "5000")
    cli = _cliente(client, admin_h)
    cr = _credito(client, admin_h, cli["id"])
    p = _pagar(client, admin_h, cr["id"], 127).json()
    r = client.post(f"{API}/pagos/{p['id']}/anular", headers=admin_h, json={"motivo": "Error de digitación"})
    assert r.status_code == 200, r.text
    res = _actual(client, admin_h)["sesion"]["resumen"]
    assert D(res["esperado"]["EFECTIVO"]) == D("2000")
    assert D(res["por_concepto"]["EGRESO_ANULACION"]) == D("127")


def test_gasto_valida_efectivo_y_categoria(client, admin_h):
    _abrir(client, admin_h, "100")
    cat = client.get(f"{API}/config/categorias-gasto", headers=admin_h).json()
    cat_id = (cat["items"] if isinstance(cat, dict) else cat)[0]["id"]
    body = {"monto": "30", "glosa": "Movilidad", "categoria_id": cat_id}
    assert client.post(f"{API}/caja/movimientos", headers=admin_h, json=body).status_code == 201
    r = client.post(f"{API}/caja/movimientos", headers=admin_h, json={**body, "monto": "80"})
    assert r.status_code == 409 and "insuficiente" in r.json()["detail"]
    r = client.post(f"{API}/caja/movimientos", headers=admin_h, json={"monto": "5", "glosa": "Sin categoría"})
    assert r.status_code == 422


def test_transferencia_entre_cajas(client, admin_h, cobrador):
    _abrir(client, admin_h, "1000")
    s_cob = _abrir(client, cobrador["h"], "0")
    r = client.post(f"{API}/caja/transferir", headers=admin_h,
                    json={"sesion_destino_id": s_cob["id"], "monto": "200", "glosa": "Sencillo"})  # fmt: skip
    assert r.status_code == 204, r.text
    assert D(_actual(client, admin_h)["sesion"]["resumen"]["esperado"]["EFECTIVO"]) == D("800")
    assert D(_actual(client, cobrador["h"])["sesion"]["resumen"]["esperado"]["EFECTIVO"]) == D("200")


def test_cierre_con_arqueo_faltante(client, admin_h):
    s = _abrir(client, admin_h, "500")
    cli = _cliente(client, admin_h)
    cr = _credito(client, admin_h, cli["id"], monto="300")
    _pagar(client, admin_h, cr["id"], "12.70")
    # esperado: 500 - 300 + 12.70 = 212.70 ; contado 212.50
    conteo = [{"valor": "200", "cantidad": 1}, {"valor": "10", "cantidad": 1},
              {"valor": "2", "cantidad": 1}, {"valor": "0.50", "cantidad": 1}]  # fmt: skip
    url = f"{API}/caja/sesiones/{s['id']}/cerrar"
    assert (
        client.post(url, headers=admin_h, json={"denominaciones": conteo}).status_code == 422
    )  # sin explicación
    r = client.post(url, headers=admin_h, json={"denominaciones": conteo, "observacion": "Faltó sencillo"})
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["estado"] == "CERRADA"
    assert D(c["esperado_efectivo"]) == D("212.70") and D(c["contado_efectivo"]) == D("212.50")
    assert D(c["diferencia"]) == D("-0.20")
    assert len(c["arqueo"]) == 4
    html = client.get(f"{API}/caja/sesiones/{s['id']}/cierre.html", headers=admin_h)
    assert html.status_code == 200 and "FALTANTE" in html.text
    # cerrada: no admite movimientos y no se cierra dos veces
    r = client.post(f"{API}/caja/sesiones/{s['id']}/cerrar", headers=admin_h, json={"denominaciones": []})
    assert r.status_code == 409


def test_cierre_rechaza_denominacion_invalida(client, admin_h):
    s = _abrir(client, admin_h, "0")
    r = client.post(f"{API}/caja/sesiones/{s['id']}/cerrar", headers=admin_h,
                    json={"denominaciones": [{"valor": "3", "cantidad": 1}]})  # fmt: skip
    assert r.status_code == 422


def test_cobrador_no_ve_caja_ajena(client, admin_h, cobrador):
    s = _abrir(client, admin_h, "0")
    assert client.get(f"{API}/caja/sesiones/{s['id']}", headers=cobrador["h"]).status_code == 404
    r = client.post(
        f"{API}/caja/sesiones/{s['id']}/cerrar", headers=cobrador["h"], json={"denominaciones": []}
    )
    assert r.status_code == 403


# ------------------------------------------------------------------ ruta
def test_ruta_hoy_incluye_atrasados_y_excluye_al_dia(client, admin_h, cobrador):
    z = cobrador["zona"]["id"]
    atrasado = _credito(client, admin_h, _cliente(client, admin_h, "11111111", zona_id=z)["id"],
                        desembolso=date.today() - timedelta(days=10))  # fmt: skip
    _credito(client, admin_h, _cliente(client, admin_h, "22222222", zona_id=z)["id"])  # primera cuota mañana
    ruta = client.get(f"{API}/ruta/hoy", headers=cobrador["h"]).json()
    ids = [x["credito_id"] for x in ruta]
    assert atrasado["id"] in ids and len(ids) == 1
    item = ruta[0]
    assert item["cuotas_vencidas"] >= 7 and D(item["mora"]) > 0
    assert D(item["a_cobrar"]) == D(item["vencido"]) + D(item["mora"])
    todos = client.get(f"{API}/ruta/hoy?todos=true", headers=cobrador["h"]).json()
    assert len(todos) == 2


def test_visita_no_pago_promesa_idempotente_y_cumplida(client, admin_h, cobrador):
    z = cobrador["zona"]["id"]
    cr = _credito(client, admin_h, _cliente(client, admin_h, zona_id=z)["id"],
                  desembolso=date.today() - timedelta(days=5))  # fmt: skip
    h = cobrador["h"]
    key = uuid.uuid4().hex
    body = {"credito_id": cr["id"], "motivo": "PROMESA", "fecha_promesa": date.today().isoformat(),
            "idempotency_key": key}  # fmt: skip
    r1 = client.post(f"{API}/ruta/visitas", headers=h, json=body)
    r2 = client.post(f"{API}/ruta/visitas", headers=h, json=body)
    assert r1.status_code == 201 and r2.status_code == 200 and r1.json()["id"] == r2.json()["id"]
    assert client.get(f"{API}/ruta/hoy", headers=h).json()[0]["promesa_hoy"] is True
    sin_fecha = client.post(f"{API}/ruta/visitas", headers=h,
                            json={**body, "fecha_promesa": None, "idempotency_key": uuid.uuid4().hex})  # fmt: skip
    assert sin_fecha.status_code == 422
    assert _pagar(client, h, cr["id"], 127, registrar_visita=True).status_code == 201
    visitas = client.get(f"{API}/ruta/visitas?credito_id={cr['id']}", headers=h).json()
    assert {v["resultado"] for v in visitas} == {"NO_PAGO", "PARCIAL"}
    promesa = next(v for v in visitas if v["resultado"] == "NO_PAGO")
    assert promesa["promesa_cumplida"] is True
    assert client.get(f"{API}/ruta/hoy", headers=h).json()[0]["visita_hoy"] == "PARCIAL"


def test_pago_offline_con_fecha_anterior(client, admin_h, cobrador):
    """La PWA sincroniza un cobro hecho ayer sin señal: usa la fecha del cobro y no duplica."""
    z = cobrador["zona"]["id"]
    cr = _credito(client, admin_h, _cliente(client, admin_h, zona_id=z)["id"],
                  desembolso=date.today() - timedelta(days=10))  # fmt: skip
    h = cobrador["h"]
    ayer = (date.today() - timedelta(days=1)).isoformat()
    key = uuid.uuid4().hex
    body = {
        "credito_id": cr["id"],
        "monto": "127",
        "fecha": ayer,
        "idempotency_key": key,
        "registrar_visita": True,
    }
    r1 = client.post(f"{API}/pagos", headers=h, json=body)
    r2 = client.post(f"{API}/pagos", headers=h, json=body)
    assert r1.status_code == 201 and r2.status_code == 200
    assert r1.json()["id"] == r2.json()["id"] and r1.json()["fecha_corte"] == ayer
    lejos = {
        **body,
        "fecha": (date.today() - timedelta(days=9)).isoformat(),
        "idempotency_key": uuid.uuid4().hex,
    }
    assert client.post(f"{API}/pagos", headers=h, json=lejos).status_code == 422


@pytest.mark.skipif(not __import__("os").environ.get("TEST_DATABASE_URL"), reason="requiere PostgreSQL")
def test_cobro_concurrente_con_cierre_no_se_pierde(client, admin_h):
    """Cobros y cierre en paralelo: todo cobro queda en el arqueo o como pendiente, nunca fuera."""
    from concurrent.futures import ThreadPoolExecutor

    s = _abrir(client, admin_h, "0")
    creditos = [
        _credito(client, admin_h, _cliente(client, admin_h, f"3333333{i}")["id"], monto="300")
        for i in range(4)
    ]
    _cerrar_body = {"denominaciones": [], "observacion": "Cierre de prueba concurrente"}

    def tarea(i):
        if i == 4:
            return client.post(
                f"{API}/caja/sesiones/{s['id']}/cerrar", headers=admin_h, json=_cerrar_body
            ).status_code
        return _pagar(client, admin_h, creditos[i]["id"], "12.70").status_code

    with ThreadPoolExecutor(max_workers=5) as ex:
        codigos = list(ex.map(tarea, range(5)))
    assert codigos[:4] == [201] * 4 and codigos[4] == 200
    cerrada = client.get(f"{API}/caja/sesiones/{s['id']}", headers=admin_h).json()
    en_caja = sum(D(m["monto"]) for m in cerrada["movimientos"] if m["concepto"] == "PAGO")
    pend = D(_actual(client, admin_h)["pendientes_monto"])
    # pendientes incluye desembolsos hechos con la caja ya cerrada (no hay); solo cobros
    assert en_caja + pend == D("50.80")
