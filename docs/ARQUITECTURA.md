# CrediDiario — Arquitectura

## 1. Hallazgos del Excel actual (`arqueodddd11.xlsx`)

| Hoja | Qué es | Uso en el sistema |
|---|---|---|
| `LIST` / `COPIA` | Cartera del día. Col. D = frecuencia/estado (`DIARIO`, `LUNES`, `MORA`), E = `VENCIDO`, G = nombre, H = rango de cuotas atrasadas (`"6-7"`, `"#"`), I = plazo, J = cuota, K = saldo actual, L = mora (`0.5` o `"1.5/1/0.5"` = mora por cuota vencida), A/B = pagos Yape/efectivo del día. Abajo: arqueo por denominaciones. | Importador (Fase 6), arqueo (Fase 4) |
| `Hoja3` / `Hoja5` | Directorio: nombre, teléfono, "SE COBRA EN" (zona/dirección) | Importador de clientes y zonas |
| `Hoja2` | Cronograma impreso (3000, 26 cuotas, 115.40 + 11.60 = 127, sin domingos) | Plantilla PDF del cronograma |
| `Hoja 1` | Ticket simple (nombre, cuota 1/26, monto, saldo) | Comprobante de pago |
| `JTA`, `CUOTAS P.`, `Hoja8` | Juntas, deudas propias con bancos, boleta de planilla | **Fuera de alcance** |

### Regla de cálculo verificada contra el Excel
```
interes_total  = capital × tasa_base × (n / cuotas_base)        # 10 % × n/26
capital_cuota  = techo_0.10(capital / n)
interes_cuota  = techo_0.10(interes_total / n)
cuota          = capital_cuota + interes_cuota
última cuota   = capital restante + interés restante (ajusta la diferencia)
```
Verificado: 3000/26 → 115.40 + 11.60 = 127 (última 125); 300/26 → 12.8; 200/26 → 8.5; 1000/39 → 29.6; 1000/52 → 23.2.
El modo de redondeo (`CEIL`/`HALF_UP`) y el paso (0.10) son parámetros.

Mora: S/ 0.50 por día **por cada cuota vencida** (`"7/6.5/6"` = 3 cuotas con 14, 13 y 12 días). Configurable por tramos.

## 2. Estructura de carpetas

```
prestamo/
├── backend/
│   ├── app/
│   │   ├── main.py                 # FastAPI, CORS, routers /api/v1
│   │   ├── core/                   # config, db, security (JWT), deps (roles), audit, masking
│   │   ├── domain/                 # LÓGICA PURA sin BD: finance.py, calendar.py, rating.py
│   │   ├── models/                 # SQLAlchemy 2 (Mapped[])
│   │   ├── schemas/                # Pydantic v2
│   │   ├── services/               # casos de uso transaccionales (créditos, pagos, caja…)
│   │   ├── api/v1/                 # routers por módulo
│   │   ├── templates/pdf/          # Jinja2 → WeasyPrint (A4, ticket 80/58 mm)
│   │   └── seed.py
│   ├── alembic/                    # migraciones
│   ├── tests/                      # pytest (domain + API)
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/                       # React 18 + Vite + TS + Tailwind + Zustand + TanStack Query + RHF + Zod
│   └── src/{api,components,features/<modulo>,stores,lib,routes}
├── deploy/
│   ├── nginx/default.conf
│   └── backup/                     # pg_dump diario (cron)
├── docker-compose.yml              # db, api, web, nginx, backup
├── .env.example
└── docs/ARQUITECTURA.md
```

## 3. Esquema de base de datos

Montos `NUMERIC(12,2)`, tasas `NUMERIC(9,6)`, fechas con zona `America/Lima`.

### Seguridad y configuración
- **usuarios** (id, username UQ, nombre, email, password_hash, rol[ADMIN|CAJERO|COBRADOR|ANALISTA], activo, ultimo_login, timestamps)
- **refresh_tokens** (id, usuario_id→usuarios, jti UQ, expira_at, revocado_at) — rotación de refresh
- **usuario_zonas** (usuario_id, zona_id) — zonas asignadas al cobrador
- **empresa** (id=1, ruc, razon_social, nombre_comercial, direccion, telefono, logo_path, texto_contrato)
- **parametros** (clave PK, valor JSONB, descripcion) — tasa_base, cuotas_base, redondeo, tope_tea, descuento anticipado, rangos SBS…
- **planes_credito** (id, frecuencia[DIARIO|SEMANAL|QUINCENAL], n_cuotas, tasa_total, activo) — plazos 26/39/52/78/104
- **tramos_mora** (id, dias_desde, dias_hasta, monto_dia)
- **feriados** (fecha PK, descripcion)
- **zonas** (id, nombre UQ, descripcion, activo)
- **series_comprobante** (id, tipo, serie UQ, correlativo)
- **denominaciones** (valor PK, tipo[BILLETE|MONEDA], activo)
- **categorias_gasto** (id, nombre)

### Clientes
- **clientes** (id, dni UQ, nombres, apellidos, celular, celular2, direccion, referencia, zona_id→zonas, cobrador_id→usuarios, negocio, lat, lng, foto_dni, foto_negocio, calificacion[NORMAL|CPP|DEFICIENTE|DUDOSO|PERDIDA], lista_negra, motivo_lista_negra, observaciones, timestamps)
- **avales** (id, cliente_id→clientes, dni, nombres, celular, direccion, parentesco)

### Créditos
- **creditos** (id, codigo UQ, cliente_id, cobrador_id, frecuencia, dia_semana, n_cuotas, capital, tasa_total, interes_total, total_pagar, cuota, fecha_desembolso, fecha_primera_cuota, fecha_fin, tem, tea, tcea, estado[VIGENTE|EN_MORA|VENCIDO|CANCELADO|REFINANCIADO|CASTIGADO], credito_origen_id→creditos, saldo_refinanciado, monto_entregado, medio_desembolso, es_migrado, creado_por, timestamps)
- **cuotas** (id, credito_id, numero, fecha_vencimiento, capital, interes, monto, capital_pagado, interes_pagado, mora_pagada, mora_condonada, estado[PENDIENTE|PARCIAL|PAGADA], fecha_pago) UQ(credito_id, numero)

### Pagos y cobranza
- **pagos** (id, serie, numero UQ(serie,numero), credito_id, fecha_hora, monto, medio[EFECTIVO|YAPE|PLIN|TRANSFERENCIA], num_operacion, aplicado_mora/interes/capital, descuento, saldo_anterior, saldo_nuevo, cobrador_id, caja_sesion_id, idempotency_key UQ, token_publico UQ, anulado, anulado_por, anulado_at, motivo_anulacion)
- **pago_detalle** (id, pago_id, cuota_id, mora, interes, capital)
- **condonaciones** (id, credito_id, cuota_id, monto, motivo, usuario_id, fecha)
- **kardex** (id, credito_id, fecha, tipo[DESEMBOLSO|PAGO|ANULACION|CONDONACION|REFINANCIACION|CASTIGO|MIGRACION], debe, haber, saldo, pago_id, usuario_id, glosa)
- **visitas** (id, credito_id, cobrador_id, fecha, resultado[PAGO|NO_PAGO|PARCIAL], motivo[NO_ESTABA|SIN_DINERO|PROMESA|OTRO], fecha_promesa, monto_promesa, promesa_cumplida, pago_id, monto_esperado, lat, lng, idempotency_key UQ)

### Caja
- **cajas** (id, nombre, tipo[OFICINA|COBRADOR], usuario_id)
- **caja_sesiones** (id, caja_id, usuario_id, fecha, apertura_at, monto_inicial, cierre_at, esperado_{efectivo,yape,plin,transferencia}, contado_{efectivo,yape,plin,transferencia}, diferencia, estado[ABIERTA|CERRADA], observacion, cerrado_por)
- **caja_movimientos** (id, sesion_id NULL=pendiente, tipo[INGRESO|EGRESO], concepto[PAGO|DESEMBOLSO|GASTO|TRANSFERENCIA|ANULACION|AJUSTE], medio, monto, categoria_id, pago_id, credito_id, sesion_contraparte_id, glosa, usuario_id, fecha)
- **arqueo_detalle** (sesion_id, denominacion, cantidad, subtotal)

### Transversal
- **auditoria** (id, usuario_id, accion, entidad, entidad_id, antes JSONB, despues JSONB, ip, user_agent, fecha)
- **importaciones** (id, archivo, estado, resumen JSONB, usuario_id, fecha)

### Relaciones principales
```
zonas 1─* clientes 1─* creditos 1─* cuotas
usuarios(COBRADOR) *─* zonas ; usuarios 1─* clientes (cobrador asignado)
creditos 1─* pagos 1─* pago_detalle *─1 cuotas
creditos 1─* kardex ; creditos 0..1─* creditos (credito_origen_id: renovación)
cajas 1─* caja_sesiones 1─* caja_movimientos ; caja_sesiones 1─* arqueo_detalle
pagos *─1 caja_sesiones
```

## 4. Decisiones
- El saldo del crédito **se deriva de las cuotas** (Σ monto − pagado); no hay campo de saldo editable → no hay descuadres.
- La mora se calcula al vuelo (fecha de corte) y se congela en `pago_detalle` al cobrar.
- Pagos con `SELECT … FOR UPDATE` sobre el crédito + `idempotency_key` UQ (offline PWA sin duplicados).
- Nada se borra: pagos anulados con reverso en kardex y caja.

### Caja y cobranza en campo (Fase 4)
- **Una caja por usuario** (oficina o cobrador), creada al abrir la primera vez. Solo una sesión abierta por usuario.
- **El dinero nunca queda fuera de un arqueo**: todo cobro, desembolso o reverso genera un movimiento. Si el usuario no tiene caja abierta, el movimiento queda *pendiente* (`sesion_id NULL`) y se incorpora a su próxima apertura.
- El **esperado** se calcula siempre desde los movimientos (monto inicial + ingresos − egresos por medio); al cerrar se congela junto al conteo por denominación. Una diferencia distinta de cero exige observación.
- **Bloqueo de la sesión** (`FOR UPDATE`) al registrar movimientos y al cerrar: un cobro concurrente con el cierre entra antes o queda pendiente, nunca se pierde (test en PostgreSQL).
- **Anulación**: si la sesión del cobro sigue abierta, el egreso de reverso va ahí; si ya cerró, queda pendiente para la siguiente caja del mismo usuario (el cierre ya firmado no se altera).
- Gastos con categoría obligatoria; ajustes solo ADMIN; transferencias de efectivo entre cajas abiertas, con validación de saldo.
- **Ruta del día**: créditos activos del cobrador (asignados o de sus zonas) con cuota de hoy, atrasos o promesa para hoy; muestra vencido + mora = a cobrar.
- **Visitas**: el cobro desde la ruta registra la visita (PAGO si cubre lo exigible, PARCIAL si no). NO PAGÓ con motivo; PROMESA exige fecha. Un pago cumple las promesas vigentes; las vencidas sin pago se marcan incumplidas en el proceso diario.
- **PWA sin señal**: la app (shell + assets) queda en caché del service worker; la API nunca se cachea ahí. La ruta del día se guarda en IndexedDB y los cobros/visitas sin señal van a una cola con su `idempotency_key` y la fecha real del cobro; se envían al volver la conexión (y cada 60 s). Errores de red se reintentan; rechazos del servidor quedan marcados para revisión. Cada operación queda atada al usuario que la registró y no se puede cerrar sesión con operaciones sin enviar.
- Fecha de cobros offline: hasta 7 días atrás para no ADMIN (`DIAS_MAX_OFFLINE`).

### Reportes, dashboard y alertas (Fase 5)
- **Estructura común**: cada reporte devuelve KPIs + tablas con columnas tipadas (`money`, `int`, `pct`, `fecha`, `texto`) y totales. Un único renderizador produce JSON (pantalla), PDF (A4 vertical u horizontal según el ancho) y Excel (hoja Resumen + una hoja por tabla, con formatos numéricos y filtros). En JSON el dinero viaja como texto, nunca como float.
- **Alcance**: los filtros (fechas, cobrador, zona, estado) se aplican sobre los créditos visibles del usuario; el cobrador queda forzado a sus propios créditos. Rentabilidad solo ADMIN/ANALISTA; colocaciones y ranking, sin cobradores.
- **Cobrador responsable** de un crédito = el asignado al crédito o, si no hay, el del cliente.
- Cartera y morosidad son **al día de hoy** (estado actual); cobranza, colocaciones, rentabilidad y productividad son **por periodo**.
- **Programado** = cuotas que vencen en el periodo, excluyendo las de créditos cerrados antes (cancelación anticipada, refinanciación o castigo). La efectividad puede superar 100 % porque lo cobrado incluye atrasos y adelantos.
- **Rentabilidad en base caja**: resultado = interés cobrado + mora cobrada − gastos de caja − capital castigado (no incluye costo de fondeo).
- **Ranking**: puntualidad = cuotas pagadas hasta su vencimiento / cuotas vencidas (mínimo 5). Apto para renovar = puntualidad ≥ 90 % y sin atraso.
- **Alertas**: vencen hoy (al día con cuota hoy), atrasados (> `alerta_atraso_dias`) y por terminar (≤ `alerta_por_terminar_cuotas`, al día). Mensajes desde plantillas editables (`plantilla_*`).
- **Canales de envío** detrás de una interfaz (`Canal`): links `wa.me` (cada apertura queda registrada para marcar "recordado hoy") y webhook JSON firmado con HMAC-SHA256 (`X-CrediDiario-Signature`, secreto `WEBHOOK_SECRET`) para N8N o un puente a WhatsApp Cloud API. Todo envío queda en `notificaciones` y en auditoría.
- **Gráficos** en SVG propio (sin dependencias): un solo eje, tooltip, leyenda con ≥ 2 series y vista de tabla en cada gráfico; paleta validada para daltonismo.


### Tope de mora (opcional)

- Parámetros `tope_mora_cuota` y `tope_mora_credito`, en soles. 0 = sin tope, que es el valor por defecto y el comportamiento del Excel.
- La regla completa vive en `finance.PoliticaMora` (tramos, gracia y topes), y `moras_pendientes()` calcula la mora del crédito entero:
  - El tope por cuota limita la mora que genera cada cuota.
  - El tope por crédito se reparte desde la cuota más antigua.
  - La mora ya pagada o condonada cuenta dentro del tope, así el total cobrado nunca lo supera, aunque el tope se active con créditos en curso.
- Rige para todos los créditos desde que se activa. Solo favorece al cliente, así que no contradice contratos ya firmados.
- El contrato y el cronograma lo mencionan cuando está activo.
- Al guardar un parámetro se valida la configuración completa. Un valor inválido se rechaza con 422 y no deja el sistema sin poder calcular.

### Importación del Excel, datos demo y backups (Fase 6)

- **Importador** (`services/importador.py`, menú *Importar Excel*, solo ADMIN):
  - Detecta la hoja de cartera por sus encabezados. Si hay varias, usa la de fecha más reciente.
  - Cruza el celular y la referencia «SE COBRA EN» con las hojas de contactos. Acepta el nombre exacto o uno que empiece igual; si la coincidencia es ambigua, la deja en blanco.
  - El archivo no se guarda en el servidor. La vista previa se revalida en el servidor después de cada edición y se confirma en una sola transacción.
  - Queda registro en la tabla `importaciones` y en la auditoría.
- **Crédito migrado** (`es_migrado`, código `MG…`, `finance.plan_migrado`):
  - Cuotas restantes = ⌈saldo ÷ cuota⌉. Si superan el plazo del Excel, el plazo se amplía con advertencia.
  - Cuotas pagadas = plazo − restantes. Se marcan PAGADA con fecha de pago igual a la de vencimiento, y se fechan hacia atrás desde la primera cuota pendiente.
  - La última cuota ajusta el redondeo para que el saldo del sistema sea exactamente el del Excel.
  - El capital y el interés de cada cuota salen de dividir por (1 + tasa del plazo).
  - No se crea movimiento de caja, porque el dinero se entregó antes del sistema.
  - Kardex MIGRACION por el saldo.
  - La mora del Excel no se migra: queda como advertencia y se negocia o condona aparte.
- **Ranking**: las cuotas de un crédito migrado que vencieron antes de la migración no cuentan para la puntualidad, porque se desconoce cuándo se pagaron.
- **Grupo MORA del Excel** (deudas negociadas): se importa como diario con advertencia, para que el administrador ajuste plazo y frecuencia.
- **Seed** (`app/seed.py`):
  - Usa los mismos servicios que la operación real.
  - Es determinista (`random.Random(2026)`).
  - Borra los movimientos de caja pendientes que genera la historia simulada.
  - Se bloquea si la base tiene clientes o está en producción.
- **Backups**:
  - `pg_dump -Fc` más un tar de `uploads/` todos los días a las 2:00. Se escribe primero a `.tmp` y se renombra.
  - `restore.sh` pide `--confirmar`, exige que no haya conexiones abiertas, guarda un backup previo y restaura con `--single-transaction`.
- **Proxy**:
  - nginx resuelve la IP real del cliente confiando solo en proxies de red privada.
  - Reescribe `X-Forwarded-For` en vez de anexarlo, así la IP de la auditoría no se puede falsificar.
  - Respeta `X-Forwarded-Proto` de Traefik.
