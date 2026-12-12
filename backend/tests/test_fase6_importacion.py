from datetime import date, datetime, timedelta
from decimal import Decimal as D
from io import BytesIO

import pytest
from openpyxl import Workbook

from tests.conftest import login
from tests.test_fase1_api import _crear_usuario, _crear_zona

API = "/api/v1/importacion"


def _excel() -> bytes:
    """Réplica sintética del formato real: hoja LIST (cartera), COPIA antigua y Hoja3 (contactos)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "LIST"
    ws.append(["YAPE", datetime(2026, 12, 10), "MORA", "DIAS", "FC", None, "NOMBRE Y APELLIDOS ", "N\ufffd CUOTAS", None,
               "CUOTA", "SALDO ACTUAL", "MORA", "SALDO CON PAGO"])  # fmt: skip
    ws.append(
        [
            None,
            None,
            None,
            "DIARIO",
            None,
            None,
            "PEREZ ROJAS ANA",
            "1",
            26.0,
            12.8,
            266.0,
            0.5,
            253.2,
            None,
            266,
        ]
    )
    ws.append(
        [None, None, None, "LUNES", None, None, "ZU\ufffdIGA TORRES LUIS", "#", "16", 465.0, 664.0, None, 199]
    )
    ws.append([None, None, None, "MORA", "VENCIDO", None, "QUISPE GALA EDGAR", "4-8", "8", 180.0, 838, "1/0.5", 658,
               "REPROGRAMADO"])  # fmt: skip
    ws.append([None, None, None, "DIARIO", None, None, "SIN PLAZO JUAN", "1", None, 20.0, 100.0])
    ws.append([None, None, None, "DIARIO", None, None, "CANCELADO YA PEDRO", "1", 26.0, 20.0, 0])
    ws.append(
        [None, None, None, "MORA", None, None, "PEREZ ROJAS ANA", "1", 10, 50.0, 400.0]
    )  # misma clienta, 2.º crédito
    old = wb.create_sheet("COPIA")  # copia antigua con el mismo formato: debe ignorarse
    old.append(["YAPEOS", datetime(2023, 11, 3), None, "DIAS", None, None, "NOMBRE Y APELLIDOS", None, None, "CUOTA",
                "SALDO ACTUAL"])  # fmt: skip
    old.append([None, None, None, "DIARIO", None, None, "ANTIGUO CLIENTE X", None, 26, 10, 100])
    c = wb.create_sheet("Hoja3")
    c.append([datetime(2026, 12, 10), "DIAS", "NOMBRE Y APELLIDOS", "telefono", "SE COBRA EN "])
    c.append([None, "DIARIO", "PEREZ ROJAS ANA MARIA", 987654321.0, "Centro (frente al mercado)"])
    c.append([None, "DIARIO", "QUISPE GALA EDGAR ANTONIO", "917991160 hija", "se acerca a la oficina "])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.fixture()
def preview(client, admin_h):
    _crear_zona(client, admin_h, "Centro")
    r = client.post(f"{API}/previsualizar", headers=admin_h,
                    files={"archivo": ("cartera.xlsx", _excel(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})  # fmt: skip
    assert r.status_code == 200, r.text
    return r.json()


def _f(preview, nombre):
    return next(f for f in preview["filas"] if f["nombre"].startswith(nombre))


def test_previsualizar_lee_cartera_y_contactos(preview):
    assert preview["meta"]["hoja_cartera"] == "LIST" and preview["meta"]["fecha_excel"] == "2026-12-10"
    nombres = [f["nombre"] for f in preview["filas"]]
    assert "ANTIGUO CLIENTE X" not in nombres and len(nombres) == 6
    ana = _f(preview, "PEREZ")
    assert ana["celular"] == "987654321" and ana["zona"] == "CENTRO"
    assert ana["referencia"].startswith("Centro (frente")
    assert (
        ana["n_cuotas"] == 26
        and D(ana["cuota"]) == D("12.80")
        and ana["pagadas"] == 5
        and ana["restantes"] == 21
    )
    assert any("Mora del Excel" in a for a in ana["advertencias"]) and ana["incluir"]
    zun = _f(preview, "ZUÑIGA")
    assert zun["frecuencia"] == "SEMANAL" and any("Ñ" in a for a in zun["advertencias"])
    q = _f(preview, "QUISPE")
    assert q["celular"] == "917991160" and q["observacion"] == "VENCIDO en el Excel; REPROGRAMADO"
    assert D(q["mora_excel"]) == D("1.50") and any("MORA" in a for a in q["advertencias"])
    sin = _f(preview, "SIN PLAZO")
    assert "Falta el número de cuotas" in sin["errores"] and sin["incluir"] is False
    assert any("cancelado" in e for e in _f(preview, "CANCELADO")["errores"])
    assert preview["resumen"]["con_error"] == 0 and preview["resumen"]["incluidas"] == 4
    assert any("un solo cliente" in a for a in preview["filas"][-1]["advertencias"])


def test_validar_tras_corregir(client, admin_h, preview):
    filas = preview["filas"]
    sin = _f(preview, "SIN PLAZO")
    sin.update(n_cuotas=26, incluir=True)
    r = client.post(f"{API}/validar", headers=admin_h, json={"filas": filas}).json()
    corregida = next(f for f in r["filas"] if f["nombre"].startswith("SIN PLAZO"))
    assert corregida["errores"] == [] and corregida["restantes"] == 5
    assert r["resumen"]["incluidas"] == 5


def test_confirmar_crea_clientes_y_creditos_migrados(client, admin_h, preview):
    cob = _crear_usuario(client, admin_h, "cobra1", "COBRADOR")
    inicio = date.today() + timedelta(days=1)
    body = {
        "filas": preview["filas"],
        "archivo": "cartera.xlsx",
        "fecha_inicio": inicio.isoformat(),
        "cobrador_id": cob["id"],
    }
    r = client.post(f"{API}/confirmar", headers=admin_h, json=body)
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["creditos"] == "4" and res["clientes"] == "3"
    assert D(res["saldo"]) == D("266") + D("664") + D("838") + D("400")
    creditos = client.get("/api/v1/creditos", headers=admin_h, params={"q": "PEREZ"}).json()["items"]
    assert len(creditos) == 2 and len({x["cliente"]["id"] for x in creditos}) == 1
    diario = next(x for x in creditos if x["frecuencia"] == "DIARIO" and D(x["saldo"]) == D("266.00"))
    c = client.get(f"/api/v1/creditos/{diario['id']}", headers=admin_h).json()
    assert c["codigo"].startswith("MG") and D(c["saldo"]) == D("266.00") and c["cuotas_pagadas"] == 5
    assert c["cuotas"][5]["fecha_vencimiento"] >= inicio.isoformat() and c["estado"] == "VIGENTE"
    k = client.get(f"/api/v1/creditos/{c['id']}/kardex", headers=admin_h).json()
    assert [x["tipo"] for x in k] == ["MIGRACION"] and D(k[0]["saldo"]) == D("266.00")
    cli = client.get(f"/api/v1/clientes/{c['cliente']['id']}", headers=admin_h).json()
    assert cli["apellidos"] == "PEREZ ROJAS" and cli["nombres"] == "ANA" and cli["zona"]["nombre"] == "CENTRO"
    # reimportar el mismo archivo: los clientes ya tienen crédito activo → error, nada se duplica
    r2 = client.post(f"{API}/confirmar", headers=admin_h, json=body)
    assert r2.status_code == 422
    hist = client.get(f"{API}/historial", headers=admin_h).json()
    assert len(hist) == 1 and hist[0]["filas_importadas"] == 4


def test_permisos_y_archivo_invalido(client, admin_h):
    _crear_usuario(client, admin_h, "caja1", "CAJERO")
    h = login(client, "caja1", "Clave1234")
    files = {"archivo": ("x.xlsx", _excel(), "application/octet-stream")}
    assert client.post(f"{API}/previsualizar", headers=h, files=files).status_code == 403
    r = client.post(
        f"{API}/previsualizar", headers=admin_h, files={"archivo": ("x.xlsx", b"no es excel", "text/plain")}
    )
    assert r.status_code == 422
    wb = Workbook()
    wb.active.append(["otra", "cosa"])
    buf = BytesIO()
    wb.save(buf)
    r = client.post(
        f"{API}/previsualizar",
        headers=admin_h,
        files={"archivo": ("x.xlsx", buf.getvalue(), "application/octet-stream")},
    )
    assert r.status_code == 422 and "cartera" in r.json()["detail"]


def test_seed_demo(db, client, admin_h, monkeypatch):
    """El seed crea 20 clientes y 30 créditos con pagos, y se niega a correr sobre datos existentes."""
    import sys

    from sqlalchemy import func, select

    from app.models import CajaMovimiento, Cliente, Credito, Pago
    from app.seed import run_seed

    monkeypatch.setattr(sys, "argv", ["app.cli", "seed"])
    run_seed(db)
    assert db.scalar(select(func.count()).select_from(Cliente)) == 20
    assert db.scalar(select(func.count()).select_from(Credito)) == 30
    assert db.scalar(select(func.count()).select_from(Pago)) > 200
    assert db.scalar(select(func.count()).select_from(CajaMovimiento)) == 0  # la historia no ensucia la caja
    estados = set(db.scalars(select(Credito.estado)))
    assert {"VIGENTE", "CANCELADO", "REFINANCIADO"} <= {e.value for e in estados}
    with pytest.raises(SystemExit):
        run_seed(db)
    # los reportes funcionan sobre la cartera demo
    r = client.get("/api/v1/reportes/cartera", headers=admin_h)
    assert r.status_code == 200 and r.json()["kpis"][0]["valor"] > 0
