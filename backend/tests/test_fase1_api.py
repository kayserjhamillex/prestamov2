from tests.conftest import login


def _crear_usuario(client, h, username, rol, zona_ids=()):
    r = client.post(
        "/api/v1/usuarios",
        headers=h,
        json={"username": username, "nombre": username.title(), "rol": rol,
              "password": "Clave1234", "zona_ids": list(zona_ids)},
    )  # fmt: skip
    assert r.status_code == 201, r.text
    return r.json()


def _crear_zona(client, h, nombre):
    r = client.post("/api/v1/config/zonas", headers=h, json={"nombre": nombre})
    assert r.status_code == 201, r.text
    return r.json()


def _cliente(dni, apellidos, **kw):
    return {"dni": dni, "nombres": "Juan", "apellidos": apellidos, "celular": "987654321", **kw}


def test_login_y_me(client, admin_h):
    r = client.get("/api/v1/auth/me", headers=admin_h)
    assert r.status_code == 200
    assert r.json()["rol"] == "ADMIN"


def test_login_incorrecto(client):
    r = client.post("/api/v1/auth/login", json={"username": "admin", "password": "mala"})
    assert r.status_code == 401


def test_refresh_rota_y_detecta_reuso(client):
    r = client.post("/api/v1/auth/login", json={"username": "admin", "password": "Admin123*"})
    rt = r.json()["refresh_token"]
    r2 = client.post("/api/v1/auth/refresh", json={"refresh_token": rt})
    assert r2.status_code == 200
    nuevo = r2.json()["refresh_token"]
    # Reusar el viejo revoca todo
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": rt}).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": nuevo}).status_code == 401


def test_sin_token_401(client):
    assert client.get("/api/v1/clientes").status_code == 401


def test_parametros_por_defecto_y_cambio_auditado(client, admin_h):
    r = client.get("/api/v1/config/parametros", headers=admin_h)
    claves = {p["clave"]: p["valor"] for p in r.json()}
    assert claves["tasa_base"] == "0.10" and claves["cuotas_base"] == 26
    r = client.put("/api/v1/config/parametros/tope_tea_referencial", headers=admin_h, json={"valor": "2.50"})
    assert r.status_code == 200 and r.json()["valor"] == "2.50"


def test_planes_por_defecto(client, admin_h):
    planes = client.get("/api/v1/config/planes", headers=admin_h).json()
    diarios = {p["n_cuotas"]: p["tasa_total"] for p in planes if p["frecuencia"] == "DIARIO"}
    assert set(diarios) == {26, 39, 52, 78, 104}
    assert diarios[26] == "0.100000" and diarios[52] == "0.200000"


def test_crud_cliente_y_dni_duplicado(client, admin_h):
    zona = _crear_zona(client, admin_h, "Mariategui")
    assert zona["nombre"] == "MARIATEGUI"
    r = client.post(
        "/api/v1/clientes", headers=admin_h, json=_cliente("12345678", "perez  gomez", zona_id=zona["id"])
    )
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["apellidos"] == "PEREZ GOMEZ" and c["zona"]["nombre"] == "MARIATEGUI"
    dup = client.post("/api/v1/clientes", headers=admin_h, json=_cliente("12345678", "Otro"))
    assert dup.status_code == 409
    r = client.patch(f"/api/v1/clientes/{c['id']}", headers=admin_h,
                     json={"negocio": "Bodega", "aval": {"nombres": "Maria Lopez"}})  # fmt: skip
    assert r.status_code == 200 and r.json()["aval"]["nombres"] == "MARIA LOPEZ"
    r = client.get("/api/v1/clientes", headers=admin_h, params={"q": "perez"})
    assert r.json()["total"] == 1


def test_dni_invalido(client, admin_h):
    r = client.post("/api/v1/clientes", headers=admin_h, json=_cliente("1234", "X"))
    assert r.status_code == 422


def test_cobrador_solo_ve_su_zona_y_datos_enmascarados(client, admin_h):
    z1 = _crear_zona(client, admin_h, "Z1")
    z2 = _crear_zona(client, admin_h, "Z2")
    _crear_usuario(client, admin_h, "cobra1", "COBRADOR", [z1["id"]])
    client.post("/api/v1/clientes", headers=admin_h, json=_cliente("11111111", "Uno", zona_id=z1["id"]))
    r2 = client.post("/api/v1/clientes", headers=admin_h, json=_cliente("22222222", "Dos", zona_id=z2["id"]))
    h = login(client, "cobra1", "Clave1234")
    data = client.get("/api/v1/clientes", headers=h).json()
    assert data["total"] == 1
    assert data["items"][0]["dni"] == "*****111"
    assert client.get(f"/api/v1/clientes/{r2.json()['id']}", headers=h).status_code == 404


def test_analista_no_puede_crear(client, admin_h):
    _crear_usuario(client, admin_h, "ana", "ANALISTA")
    h = login(client, "ana", "Clave1234")
    assert client.post("/api/v1/clientes", headers=h, json=_cliente("33333333", "Tres")).status_code == 403


def test_lista_negra_requiere_motivo(client, admin_h):
    c = client.post("/api/v1/clientes", headers=admin_h, json=_cliente("44444444", "Cuatro")).json()
    url = f"/api/v1/clientes/{c['id']}/lista-negra"
    assert client.put(url, headers=admin_h, json={"lista_negra": True}).status_code == 422
    r = client.put(url, headers=admin_h, json={"lista_negra": True, "motivo": "No pagó"})
    assert r.status_code == 200 and r.json()["lista_negra"] is True


def test_subida_foto_valida_contenido(client, admin_h):
    c = client.post("/api/v1/clientes", headers=admin_h, json=_cliente("55555555", "Cinco")).json()
    url = f"/api/v1/clientes/{c['id']}/fotos/dni"
    falso = client.post(url, headers=admin_h, files={"file": ("x.jpg", b"<script>", "image/jpeg")})
    assert falso.status_code == 415
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 50
    ok = client.post(url, headers=admin_h, files={"file": ("x.png", png, "image/png")})
    assert ok.status_code == 200 and ok.json()["foto_dni"].endswith(".png")
    assert client.get(url, headers=admin_h).status_code == 200
