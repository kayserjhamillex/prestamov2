"""Importación de la cartera desde el Excel actual (hoja tipo LIST + hojas de contactos).

Flujo: `leer_excel` → filas con errores/advertencias → el usuario corrige en pantalla →
`validar` (misma regla en servidor) → `importar` en una sola transacción.
"""

from __future__ import annotations

import re
import unicodedata
import zipfile
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import Any

from fastapi import HTTPException, status
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import finance as fin
from app.models import Cliente, Credito, Cuota, EstadoCuota, Frecuencia, MedioPago, TipoKardex, Usuario, Zona
from app.services import creditos as csvc
from app.services.config_loader import load_config

MAX_BYTES = 5 * 1024 * 1024
MAX_FILAS = 2000
GRUPO_FRECUENCIA = {"DIARIO": "DIARIO", "CAJA": "DIARIO", "MORA": "DIARIO", "LUNES": "SEMANAL", "SEMANAL": "SEMANAL",
                    "QUINCENAL": "QUINCENAL"}  # fmt: skip


def normalizar(nombre: str | None) -> str:
    s = unicodedata.normalize("NFKD", str(nombre or "").replace("Ñ", "N").replace("ñ", "n"))
    s = s.encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^A-Za-z ]", " ", s)).strip().upper()


def _dec(v: Any) -> Decimal | None:
    if v is None or v == "":
        return None
    try:
        d = Decimal(str(v).replace("S/.", "").replace("S/", "").replace(",", "").strip())
    except InvalidOperation:
        return None
    return d.quantize(Decimal("0.01"))


def _mora_excel(v: Any) -> Decimal | None:
    """La columna MORA trae números o listas por cuota como '1.5/1/0.5'."""
    if v is None or v == "":
        return None
    partes = [_dec(p) for p in str(v).split("/")]
    return sum((p for p in partes if p is not None), Decimal("0")) if any(partes) else None


def _celular(v: Any) -> str | None:
    digitos = re.sub(r"\D", "", str(v or "").split(".")[0] if isinstance(v, float) else str(v or ""))
    m = re.search(r"9\d{8}", digitos)
    return m.group(0) if m else None


def _referencia(texto: Any) -> str | None:
    t = re.sub(r"\s+", " ", str(texto or "")).strip(" .-")
    return t[:250].capitalize() if t else None


@dataclass
class Fila:
    fila: int  # n.º de fila en el Excel
    nombre: str
    grupo: str = ""
    frecuencia: str = "DIARIO"
    n_cuotas: int | None = None
    cuota: Decimal | None = None
    saldo: Decimal | None = None
    mora_excel: Decimal | None = None
    celular: str | None = None
    referencia: str | None = None  # "SE COBRA EN" del Excel
    zona: str | None = None
    observacion: str | None = None
    incluir: bool = True
    # calculados por validar()
    pagadas: int | None = None
    restantes: int | None = None
    cliente_existente_id: int | None = None
    errores: list[str] = field(default_factory=list)
    advertencias: list[str] = field(default_factory=list)


# ------------------------------------------------------------------------------ lectura
def _encontrar_encabezado(
    ws, requeridos: tuple[str, ...], max_filas: int = 10
) -> tuple[int, dict[str, int]] | None:
    for r in range(1, min(ws.max_row, max_filas) + 1):
        cols = {normalizar(c.value): i for i, c in enumerate(ws[r]) if c.value not in (None, "")}
        if all(any(req in k for k in cols) for req in requeridos):
            return r, cols
    return None


def _col(cols: dict[str, int], *claves: str) -> int | None:
    for clave in claves:
        for k, i in cols.items():
            if clave in k:
                return i
    return None


def leer_excel(contenido: bytes) -> tuple[list[Fila], dict[str, Any]]:
    if len(contenido) > MAX_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "El archivo supera 5 MB")
    if not contenido.startswith(b"PK"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "El archivo no es un Excel .xlsx válido")
    try:
        wb = load_workbook(BytesIO(contenido), data_only=True, read_only=False)
    except (zipfile.BadZipFile, KeyError, ValueError, OSError) as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "No se pudo leer el Excel") from e

    candidatas = []  # (fecha del encabezado, orden, hoja, fila, columnas)
    contactos: dict[str, dict[str, str | None]] = {}
    hojas_contactos: list[str] = []
    for orden, ws in enumerate(wb.worksheets):
        enc = _encontrar_encabezado(ws, ("NOMBRE Y APELLIDOS", "SALDO ACTUAL"))
        if enc:
            fechas = [c.value for c in ws[enc[0]] if isinstance(c.value, datetime)]
            candidatas.append((max(fechas) if fechas else datetime.min, -orden, ws, *enc))
            continue
        enc = _encontrar_encabezado(ws, ("NOMBRE", "TELEFONO"))
        if enc:
            r0, cols = enc
            c_nom, c_tel, c_zona = _col(cols, "NOMBRE"), _col(cols, "TELEFONO"), _col(cols, "SE COBRA")
            hojas_contactos.append(ws.title)
            for row in ws.iter_rows(min_row=r0 + 1, values_only=True):
                nombre = normalizar(row[c_nom]) if c_nom is not None and c_nom < len(row) else ""
                if len(nombre) < 5:
                    continue
                dato = contactos.setdefault(nombre, {"celular": None, "referencia": None})
                if c_tel is not None and c_tel < len(row):
                    dato["celular"] = dato["celular"] or _celular(row[c_tel])
                if c_zona is not None and c_zona < len(row):
                    dato["referencia"] = dato["referencia"] or _referencia(row[c_zona])
    # Si hay varias (p. ej. una COPIA antigua), se usa la de fecha más reciente en el encabezado.
    cartera = max(candidatas, key=lambda c: (c[0], c[1]))[2:] if candidatas else None
    fecha_excel = max(candidatas, key=lambda c: (c[0], c[1]))[0] if candidatas else None
    if cartera is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "No se encontró la hoja de cartera (encabezados 'NOMBRE Y APELLIDOS' y 'SALDO ACTUAL')")  # fmt: skip
    ws, r0, cols = cartera
    c_nom = _col(cols, "NOMBRE Y APELLIDOS")
    c_grupo = _col(cols, "DIAS")
    c_fc = _col(cols, "FC")
    c_cuota = _col(cols, "CUOTA")  # 'CUOTA' (monto); 'N CUOTAS' es la cuota que se cobra hoy
    for k, i in cols.items():
        if k == "CUOTA":
            c_cuota = i
    c_saldo = _col(cols, "SALDO ACTUAL")
    c_mora = next((i for k, i in cols.items() if k == "MORA" and i > (c_nom or 0)), None)
    c_obs = (c_saldo + 3) if c_saldo is not None else None  # columna sin título con 'REPROGRAMADO', etc.
    filas: list[Fila] = []
    for r, row in enumerate(ws.iter_rows(min_row=r0 + 1, values_only=True), start=r0 + 1):
        nombre = str(row[c_nom] or "").strip() if c_nom < len(row) else ""
        if len(normalizar(nombre)) < 3:
            continue
        if len(filas) >= MAX_FILAS:
            break
        grupo = normalizar(row[c_grupo]) if c_grupo is not None else ""
        n_raw = row[c_cuota - 1] if c_cuota else None  # el plazo está en la columna sin título antes de CUOTA
        try:
            n_cuotas = int(Decimal(str(n_raw))) if n_raw not in (None, "") else None
        except (InvalidOperation, ValueError):
            n_cuotas = None
        obs = []
        if c_fc is not None and normalizar(row[c_fc]) == "VENCIDO":
            obs.append("VENCIDO en el Excel")
        if c_obs is not None and c_obs < len(row) and isinstance(row[c_obs], str) and row[c_obs].strip():
            obs.append(row[c_obs].strip())
        nombre = nombre.replace("\ufffd", "Ñ")  # el archivo original perdió la Ñ (ZU�IGA → ZUÑIGA)
        contacto = _buscar_contacto(normalizar(nombre), contactos)
        filas.append(Fila(
            fila=r, nombre=re.sub(r"\s+", " ", nombre).upper(), grupo=grupo,
            frecuencia=GRUPO_FRECUENCIA.get(grupo, "DIARIO"), n_cuotas=n_cuotas,
            cuota=_dec(row[c_cuota]) if c_cuota is not None else None,
            saldo=_dec(row[c_saldo]) if c_saldo is not None else None,
            mora_excel=_mora_excel(row[c_mora]) if c_mora is not None else None,
            celular=contacto.get("celular"), referencia=contacto.get("referencia"),
            observacion="; ".join(obs) or None,
        ))  # fmt: skip
    meta = {
        "hoja_cartera": ws.title,
        "hojas_contactos": hojas_contactos,
        "contactos": len(contactos),
        "fecha_excel": fecha_excel.date().isoformat()
        if fecha_excel and fecha_excel != datetime.min
        else None,
    }
    return filas, meta


def _buscar_contacto(nombre: str, contactos: dict[str, dict]) -> dict:
    """Coincidencia exacta o por prefijo de palabras ('QUISPE GALA EDGAR' ↔ 'QUISPE GALA EDGAR ANTONIO')."""
    if nombre in contactos:
        return contactos[nombre]
    tokens = nombre.split()
    candidatos = [
        v
        for k, v in contactos.items()
        if k.split()[: len(tokens)] == tokens or tokens[: len(k.split())] == k.split()
    ]
    return candidatos[0] if len(candidatos) == 1 else {}


def sugerir_zonas(db: Session, filas: list[Fila]) -> None:
    """Propone una zona existente si su nombre aparece en la referencia de cobro."""
    zonas = [normalizar(z.nombre) for z in db.scalars(select(Zona).where(Zona.activo.is_(True)))]
    for f in filas:
        ref = normalizar(f.referencia)
        if not f.zona and ref:
            f.zona = next((z for z in sorted(zonas, key=len, reverse=True) if z and z in ref), None)


# ------------------------------------------------------------------------------ validación
def validar(db: Session, filas: list[Fila]) -> list[Fila]:
    cfg = load_config(db)
    existentes = {normalizar(f"{c.apellidos} {c.nombres}"): c for c in db.scalars(select(Cliente))}
    con_credito = set(db.scalars(select(Credito.cliente_id).where(Credito.estado.in_(csvc.ACTIVOS))))
    vistos: dict[str, int] = {}
    for f in filas:
        f.errores, f.advertencias = [], []
        f.pagadas = f.restantes = f.cliente_existente_id = None
        clave = normalizar(f.nombre)
        if len(clave.split()) < 2:
            f.errores.append("Nombre incompleto (se requieren apellidos y nombres)")
        if f.frecuencia not in ("DIARIO", "SEMANAL", "QUINCENAL"):
            f.errores.append("Frecuencia inválida")
        if not f.n_cuotas or f.n_cuotas < 1:
            f.errores.append("Falta el número de cuotas")
        if not f.cuota or f.cuota <= 0:
            f.errores.append("Falta el monto de la cuota")
        if f.saldo is None or f.saldo <= 0:
            f.errores.append("Saldo en cero: crédito ya cancelado")
        if f.celular and not re.fullmatch(r"9\d{8}", f.celular):
            f.errores.append("Celular inválido (9 dígitos, empieza con 9)")
        if not f.errores:
            plan = fin.plan_migrado(
                f.n_cuotas, f.cuota, f.saldo, fin.tasa_por_plazo(f.n_cuotas, cfg.tasa_base, cfg.cuotas_base)
            )
            f.pagadas, f.restantes = plan.pagadas, plan.n_cuotas - plan.pagadas
            if plan.ajustado:
                f.advertencias.append(
                    f"El saldo requiere {plan.n_cuotas} cuotas: se amplía el plazo de {f.n_cuotas}"
                )
        if clave in vistos:
            f.advertencias.append(
                f"Mismo nombre que la fila {vistos[clave]}: será un solo cliente con ambos créditos"
            )
        vistos.setdefault(clave, f.fila)
        cli = existentes.get(clave)
        if cli is not None:
            f.cliente_existente_id = cli.id
            if cli.id in con_credito:
                f.errores.append("El cliente ya tiene un crédito activo en el sistema")
            else:
                f.advertencias.append("Cliente ya registrado: se le asigna el crédito")
        if f.grupo.startswith("MORA"):
            f.advertencias.append("Grupo MORA (deuda negociada): revise plazo y frecuencia")
        if f.mora_excel:
            f.advertencias.append(
                f"Mora del Excel S/ {f.mora_excel} no se migra: el sistema calcula la mora desde hoy"
            )
        if not f.celular:
            f.advertencias.append("Sin celular")
        if "Ñ" in f.nombre:
            f.advertencias.append("Revise el nombre: el Excel tenía un carácter dañado y se restauró como Ñ")
    return filas


def a_dict(f: Fila) -> dict[str, Any]:
    d = asdict(f)
    for k in ("cuota", "saldo", "mora_excel"):
        d[k] = str(d[k]) if d[k] is not None else None
    return d


# ------------------------------------------------------------------------------ importación
def _separar_nombre(nombre: str) -> tuple[str, str]:
    """El Excel trae 'APELLIDO1 APELLIDO2 NOMBRES'. 'VDA DE' / 'DE LA' se mantienen en los apellidos."""
    t = nombre.split()
    i, apellidos = 0, []
    while i < len(t) and len(apellidos) < 2:
        if t[i] in ("DE", "DEL", "LA", "LOS", "VDA", "VDA.") and i + 1 < len(t):
            apellidos.append(f"{t[i]} {t[i + 1]}")
            i += 2
            continue
        apellidos.append(t[i])
        i += 1
    nombres = " ".join(t[i:]) or apellidos.pop()
    return " ".join(apellidos), nombres


def importar(
    db: Session, filas: list[Fila], user: Usuario, fecha_inicio: date, cobrador_id: int | None
) -> dict:
    cfg = load_config(db)
    validar(db, filas)
    elegidas = [f for f in filas if f.incluir]
    con_error = [f.fila for f in elegidas if f.errores]
    if con_error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"Corrija o excluya las filas con errores: {', '.join(map(str, con_error[:20]))}")  # fmt: skip
    if not elegidas:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "No hay filas seleccionadas")
    zonas = {normalizar(z.nombre): z for z in db.scalars(select(Zona))}
    creados = {"clientes": 0, "clientes_existentes": 0, "creditos": 0, "zonas": 0, "saldo": Decimal("0")}
    nuevos: dict[str, Cliente] = {}  # nombre repetido en el archivo = mismo cliente con varios créditos
    for f in elegidas:
        zona = None
        if f.zona:
            zona = zonas.get(normalizar(f.zona))
            if zona is None:
                zona = Zona(nombre=normalizar(f.zona)[:80])
                db.add(zona)
                db.flush()
                zonas[normalizar(zona.nombre)] = zona
                creados["zonas"] += 1
        if f.cliente_existente_id:
            cliente = db.get(Cliente, f.cliente_existente_id)
            creados["clientes_existentes"] += 1
        elif normalizar(f.nombre) in nuevos:
            cliente = nuevos[normalizar(f.nombre)]
        else:
            apellidos, nombres = _separar_nombre(normalizar(f.nombre))
            cliente = Cliente(nombres=nombres, apellidos=apellidos, celular=f.celular, referencia=f.referencia,
                              zona_id=zona.id if zona else None, cobrador_id=cobrador_id,
                              observaciones="Migrado desde Excel")  # fmt: skip
            db.add(cliente)
            db.flush()
            nuevos[normalizar(f.nombre)] = cliente
            creados["clientes"] += 1
        _credito_migrado(db, cliente, f, user, fecha_inicio, cobrador_id, cfg)
        creados["creditos"] += 1
        creados["saldo"] += f.saldo
    db.flush()
    csvc.actualizar_estados(db, fecha_inicio)
    return creados


def _credito_migrado(
    db: Session, cliente: Cliente, f: Fila, user: Usuario, inicio: date, cobrador_id, cfg
) -> Credito:
    frec = Frecuencia(f.frecuencia)
    tasa = fin.tasa_por_plazo(f.n_cuotas, cfg.tasa_base, cfg.cuotas_base)
    plan = fin.plan_migrado(f.n_cuotas, f.cuota, f.saldo, tasa)
    restantes = fin.generar_fechas(inicio - timedelta(days=1), plan.n_cuotas - plan.pagadas, frec, cfg.feriados,
                                   primera_cuota=inicio)  # fmt: skip
    pagadas = fin.fechas_hacia_atras(restantes[0], plan.pagadas, frec, cfg.feriados)
    fechas = pagadas + restantes
    desembolso = fin.fechas_hacia_atras(fechas[0], 1, frec, cfg.feriados)[0]
    cuotas = []
    for i, ((cap, inte), fv) in enumerate(zip(plan.cuotas, fechas, strict=True), start=1):
        q = Cuota(numero=i, fecha_vencimiento=fv, capital=cap, interes=inte)
        if i <= plan.pagadas:
            q.capital_pagado, q.interes_pagado = cap, inte
            q.estado, q.fecha_pago = EstadoCuota.PAGADA, fv
        cuotas.append(q)
    credito = Credito(
        cliente_id=cliente.id, cobrador_id=cobrador_id, frecuencia=frec, n_cuotas=plan.n_cuotas, capital=plan.capital,
        tasa_total=tasa, interes_total=plan.interes_total, total_pagar=plan.total_pagar, cuota=f.cuota,
        fecha_desembolso=desembolso, fecha_primera_cuota=fechas[0], fecha_fin=fechas[-1],
        estado=fin.EstadoCredito.VIGENTE, monto_entregado=plan.capital, medio_desembolso=MedioPago.EFECTIVO,
        es_migrado=True, creado_por=user.id, cuotas=cuotas,
        observaciones=f"Migrado desde Excel (fila {f.fila})" + (f". {f.observacion}" if f.observacion else ""),
    )  # fmt: skip
    db.add(credito)
    db.flush()
    credito.codigo = f"MG{inicio:%y}-{credito.id:06d}"
    csvc.registrar_kardex(db, credito, TipoKardex.MIGRACION, cargo=f.saldo, usuario=user,
                          glosa=f"Saldo migrado desde Excel: S/ {f.saldo} en {plan.n_cuotas - plan.pagadas} cuotas "
                          f"({plan.pagadas} pagadas antes de migrar)")  # fmt: skip
    return credito
