"""Datos de demostración: 20 clientes, 30 créditos y ~2 meses de pagos con perfiles realistas.

    python -m app.cli seed            # solo en una base sin clientes
    python -m app.cli seed --force    # agrega igual (nunca en producción)

Usa los mismos servicios que la aplicación (créditos, pagos, visitas), así que cronogramas,
mora, kardex y estados salen exactamente como en la operación real. Determinista (random.seed).
"""

import random
import sys
import uuid
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.core.time import today
from app.models import (
    CajaMovimiento,
    Cliente,
    Credito,
    Frecuencia,
    MotivoNoPago,
    Rol,
    Usuario,
    Visita,
    Zona,
    usuario_zonas,
)
from app.schemas.credito import CreditoCreate
from app.schemas.pago import PagoCreate
from app.services import creditos as csvc
from app.services import pagos as psvc
from app.services import ruta as ruta_svc
from app.services.config_loader import load_config

NOMBRES = ["María Elena", "José Luis", "Rosa", "Juan Carlos", "Carmen", "Luis Alberto", "Ana Lucía", "Pedro",
           "Gladys", "Wilfredo", "Yolanda", "Edwin", "Maribel", "Teodoro", "Flor de María", "Richard", "Nancy",
           "Hugo", "Elizabeth", "Marco Antonio"]  # fmt: skip
APELLIDOS = ["Quispe Huamán", "Rojas Poma", "Huaranga Ccanto", "Mendoza Rivera", "Ccahuana Limaylla", "Ramos Inga",
             "Torres Vílchez", "Ninahuanca Ríos", "Salazar Orihuela", "Camposano Lazo", "Vilcahuamán Soto",
             "Paucar Meza", "Huamán Castro", "Lapa Aliaga", "Rivera Chuquillanqui", "Gonzales Cóndor",
             "Cristóbal León", "Ticse Baquerizo", "Arias Zevallos", "Matos Ccente"]  # fmt: skip
NEGOCIOS = ["Bodega", "Puesto de verduras", "Venta de jugos", "Taller de costura", "Ferretería", "Venta de ropa",
            "Restaurante", "Panadería", "Abarrotes", "Venta de calzado"]  # fmt: skip
CALLES = ["Jr. Huánuco", "Av. Giráldez", "Jr. Ica", "Av. Huancavelica", "Jr. Ancash", "Av. Mariscal Castilla",
          "Jr. Arequipa", "Av. Ferrocarril", "Jr. Puno", "Calle Real"]  # fmt: skip
ZONAS = [("EL TAMBO", "Mercado Modelo y alrededores"), ("CHILCA", "Av. Leoncio Prado"),
         ("HUANCAYO CENTRO", "Calle Real y Mercado Mayorista"), ("PILCOMAYO", "Paradero principal")]  # fmt: skip

# perfil → probabilidad de pagar cada día, monto relativo, días en que deja de pagar
PERFILES = {"puntual": (1.0, 1), "irregular": (0.75, 1), "moroso": (0.6, 1), "adelanta": (1.0, 2)}


def _usuario(db: Session, username: str, nombre: str, rol: Rol, zonas: list[Zona]) -> Usuario:
    u = db.scalar(select(Usuario).where(Usuario.username == username))
    if u is None:
        u = Usuario(username=username, nombre=nombre, rol=rol, password_hash=hash_password("Demo1234*"))
        db.add(u)
        db.flush()
        for z in zonas:
            db.execute(usuario_zonas.insert().values(usuario_id=u.id, zona_id=z.id))
    return u


def run_seed(db: Session, *, on_start: bool = False) -> None:
    force = not on_start and "--force" in sys.argv
    if settings.is_production and not (force or on_start):
        print("Seed bloqueado en producción.")
        sys.exit(1)

    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(891734205)"))
    has_clients = db.scalar(select(Cliente.id).limit(1)) is not None
    if on_start and (has_clients or db.scalar(select(CajaMovimiento.id).limit(1)) is not None):
        print("Seed de arranque omitido: la base ya tiene clientes o movimientos de caja.")
        return
    if has_clients and not force:
        print("La base ya tiene clientes: el seed solo corre en una base vacía (use --force para agregar igual).")
        sys.exit(1)
    rnd = random.Random(2026)
    hoy = today()
    admin = db.scalar(select(Usuario).where(Usuario.rol == Rol.ADMIN).order_by(Usuario.id))
    zonas = []
    for nombre, desc in ZONAS:
        z = db.scalar(select(Zona).where(Zona.nombre == nombre))
        if z is None:
            z = Zona(nombre=nombre, descripcion=desc)
            db.add(z)
            db.flush()
        zonas.append(z)
    cobradores = [
        _usuario(db, "cobrador1", "Cobrador Demo Norte", Rol.COBRADOR, zonas[:2]),
        _usuario(db, "cobrador2", "Cobrador Demo Sur", Rol.COBRADOR, zonas[2:]),
    ]
    _usuario(db, "cajero", "Cajero Demo", Rol.CAJERO, [])
    _usuario(db, "analista", "Analista Demo", Rol.ANALISTA, [])

    clientes = []
    for i in range(20):
        zona = zonas[i % 4]
        nombres, apellidos = NOMBRES[i], APELLIDOS[i]
        c = Cliente(
            dni=f"{70000000 + i * 1373:08d}", nombres=nombres.upper(), apellidos=apellidos.upper(),
            celular=f"9{rnd.randint(10_000_000, 99_999_999)}", direccion=f"{rnd.choice(CALLES)} {rnd.randint(100, 1999)}",
            referencia="Frente al mercado" if i % 3 == 0 else None, negocio=rnd.choice(NEGOCIOS), zona_id=zona.id,
            cobrador_id=cobradores[0 if i % 4 < 2 else 1].id,
            lat=Decimal("-12.0651") + Decimal(rnd.randint(-300, 300)) / 10000,
            lng=Decimal("-75.2049") + Decimal(rnd.randint(-300, 300)) / 10000,
            observaciones="Cliente de demostración",
        )  # fmt: skip
        db.add(c)
        clientes.append(c)
    db.flush()

    # 30 créditos: 20 iniciales (uno por cliente) + 10 segundos créditos/renovaciones
    planes = [(26, Frecuencia.DIARIO)] * 6 + [
        (39, Frecuencia.DIARIO),
        (52, Frecuencia.DIARIO),
        (8, Frecuencia.SEMANAL),
    ]
    montos = [300, 500, 800, 1000, 1200, 1500, 2000, 2500, 3000, 4000]
    perfiles = ["puntual"] * 9 + ["irregular"] * 6 + ["moroso"] * 3 + ["adelanta"] * 2
    rnd.shuffle(perfiles)
    pendientes: list[tuple[Credito, str]] = []
    for i, cli in enumerate(clientes):
        n, frec = rnd.choice(planes)
        desembolso = hoy - timedelta(days=rnd.randint(25, 62))
        data = CreditoCreate(cliente_id=cli.id, monto=Decimal(rnd.choice(montos)), n_cuotas=n, frecuencia=frec,
                             fecha_desembolso=desembolso)  # fmt: skip
        pendientes.append((csvc.crear_credito(db, data, admin), perfiles[i]))
    db.flush()

    print("Generando pagos de los últimos 2 meses…")
    cfg = load_config(db)
    n_pagos = 0
    for credito, perfil in pendientes:
        n_pagos += _simular_pagos(db, rnd, credito, perfil, admin, hoy, cfg)

    # 10 créditos más: renovaciones de buenos pagadores y segundos créditos recientes
    buenos = [c for c, p in pendientes if p in ("puntual", "adelanta") and c.estado in csvc.ACTIVOS]
    extra = 0
    for credito in buenos[:5]:
        data = CreditoCreate(cliente_id=credito.cliente_id, monto=credito.capital + 500, n_cuotas=26,
                             frecuencia=Frecuencia.DIARIO, fecha_desembolso=hoy - timedelta(days=rnd.randint(3, 10)),
                             credito_origen_id=credito.id)  # fmt: skip
        nuevo = csvc.crear_credito(db, data, admin)
        n_pagos += _simular_pagos(db, rnd, nuevo, "puntual", admin, hoy, cfg)
        extra += 1
    sin_activo = [c for c in clientes if not db.scalar(
        select(Credito.id).where(Credito.cliente_id == c.id, Credito.estado.in_(csvc.ACTIVOS)))]  # fmt: skip
    for cli in (sin_activo + clientes)[: 10 - extra]:
        if db.scalar(
            select(Credito.id).where(Credito.cliente_id == cli.id, Credito.estado.in_(csvc.ACTIVOS))
        ):
            continue
        data = CreditoCreate(cliente_id=cli.id, monto=Decimal(rnd.choice(montos)), n_cuotas=26,
                             frecuencia=Frecuencia.DIARIO, fecha_desembolso=hoy - timedelta(days=rnd.randint(1, 12)))  # fmt: skip
        nuevo = csvc.crear_credito(db, data, admin)
        n_pagos += _simular_pagos(db, rnd, nuevo, "irregular", admin, hoy, cfg)
        extra += 1
    while extra < 10:  # completar hasta 30 con créditos para clientes sin uno activo
        libres = [c for c in clientes if not db.scalar(
            select(Credito.id).where(Credito.cliente_id == c.id, Credito.estado.in_(csvc.ACTIVOS)))]  # fmt: skip
        if not libres:
            break
        data = CreditoCreate(cliente_id=libres[0].id, monto=Decimal(500), n_cuotas=26, frecuencia=Frecuencia.DIARIO,
                             fecha_desembolso=hoy - timedelta(days=2))  # fmt: skip
        csvc.crear_credito(db, data, admin)
        extra += 1

    # Los movimientos de caja de la historia simulada no corresponden a ningún arqueo real.
    db.execute(delete(CajaMovimiento).where(CajaMovimiento.sesion_id.is_(None)))
    csvc.actualizar_estados(db, hoy)
    db.commit()
    total = db.scalar(select(func.count()).select_from(Credito))
    print(f"Listo: {len(clientes)} clientes, {total} créditos, {n_pagos} pagos.")
    print("Usuarios demo (clave Demo1234*): cobrador1, cobrador2, cajero, analista.")


def _simular_pagos(
    db: Session, rnd: random.Random, credito: Credito, perfil: str, user: Usuario, hoy: date, cfg
) -> int:
    prob, factor = PERFILES[perfil]
    corte_moroso = len(credito.cuotas) // 3 if perfil == "moroso" else None
    cobrador_id = credito.cliente.cobrador_id
    cobrador = db.get(Usuario, cobrador_id) if cobrador_id else user
    n = 0
    for i, cuota in enumerate(credito.cuotas):
        fecha = cuota.fecha_vencimiento
        if fecha >= hoy or credito.estado not in csvc.ACTIVOS:
            break
        if corte_moroso is not None and i >= corte_moroso:
            if rnd.random() < 0.3:  # el cobrador visita y no le pagan
                ruta_svc.registrar_no_pago(
                    db, credito, cobrador, fecha=fecha, motivo=rnd.choice(list(MotivoNoPago)[:2]),
                    fecha_promesa=None, monto_promesa=None, observacion=None, lat=None, lng=None,
                    idempotency_key=uuid.uuid4().hex, esperado=credito.cuota,
                )  # fmt: skip
            continue
        if rnd.random() > prob:
            continue
        vencido, mora, _ = ruta_svc.monto_vencido(credito, fecha, cfg)
        exigible = vencido + mora
        monto = credito.cuota * factor
        if perfil == "puntual" or (perfil == "irregular" and rnd.random() < 0.4):
            monto = max(monto, exigible)  # paga todo lo del día (y se pone al día)
        deuda = credito.saldo + mora
        monto = min(monto, deuda)
        if monto <= 0:
            break
        data = PagoCreate(credito_id=credito.id, monto=monto.quantize(Decimal("0.01")), fecha=fecha,
                          idempotency_key=uuid.uuid4().hex, registrar_visita=True)  # fmt: skip
        pago, _ = psvc.registrar_pago(db, credito, data, user)
        pago.cobrador_id = cobrador.id  # la historia se atribuye al cobrador de la zona
        db.execute(update(Visita).where(Visita.pago_id == pago.id).values(cobrador_id=cobrador.id))
        n += 1
        csvc.refrescar_estado(credito, fecha)
    # Un par de cancelaciones anticipadas para que existan créditos CANCELADOS
    if perfil == "adelanta" and credito.estado in csvc.ACTIVOS and rnd.random() < 0.5:
        data = PagoCreate(credito_id=credito.id, cancelacion_total=True, fecha=hoy - timedelta(days=1),
                          idempotency_key=uuid.uuid4().hex)  # fmt: skip
        psvc.registrar_pago(db, credito, data, user)
        n += 1
    db.flush()
    return n
