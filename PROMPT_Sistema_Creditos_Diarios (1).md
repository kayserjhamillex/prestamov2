# PROMPT PARA CLAUDE CODE — Sistema de Créditos Diarios ("CrediDiario")

## Rol
Eres un ingeniero full-stack senior. Construye un sistema web completo, listo para producción, para una empresa de microcréditos diarios en Huancayo, Perú. Hoy opera con Excel; el sistema debe replicar EXACTAMENTE su modelo de negocio, pero con trazabilidad total, comprobantes y reportes.

Trabaja por fases, crea commits por fase y no avances a la siguiente sin que la anterior compile, tenga migraciones y tests básicos pasando.

---

## Stack obligatorio
- **Backend:** FastAPI + Python 3.12, SQLAlchemy 2 + Alembic, PostgreSQL 16, Pydantic v2, JWT (access + refresh).
- **Frontend:** React 18 + Vite + TypeScript + Tailwind CSS + Zustand + TanStack Query + React Hook Form + Zod.
- **PDF:** WeasyPrint (plantillas HTML/Jinja2) para A4 y ticket térmico 80 mm/58 mm.
- **Excel:** openpyxl para importación/exportación.
- **Infra:** Docker + docker-compose (api, web, db, nginx). Desplegable en Dokploy.
- Moneda: Soles (S/), zona horaria `America/Lima`, todo el UI en español.
- Montos con `NUMERIC(12,2)`, nunca float. Redondeo a 0.10 configurable en cuotas.

---

## Modelo de negocio (cómo opera hoy — replicar tal cual)
1. **Crédito diario de interés plano (flat).**
   - Interés = Capital × tasa_por_periodo × (n_cuotas / 26). Base: **10 % cada 26 cuotas** (configurable).
   - Total a pagar = Capital + Interés.
   - Cuota diaria = Total / n_cuotas (redondeada; la última cuota ajusta la diferencia).
   - Cada cuota tiene parte de capital e interés **fijas** (ej.: S/ 3,000, 26 cuotas → cuota S/ 127 = 115.40 capital + 11.60 interés; última cuota ajusta a S/ 125).
2. **Plazos:** 26, 39, 52, 78, 104 cuotas (configurables).
3. **Frecuencia:** DIARIO (lunes a sábado, **sin domingos ni feriados**: tabla de feriados editable), SEMANAL (ej. viernes) o QUINCENAL.
4. **Mora:** recargo fijo por día de atraso (configurable por tramo, ej. S/ 0.50 por día), acumulado por cuota vencida no pagada. Condonación de mora solo con rol ADMIN y motivo obligatorio.
5. **Estados del crédito:** `VIGENTE` → `EN_MORA` (≥1 cuota atrasada) → `VENCIDO` (pasó la fecha final con saldo) → `CANCELADO` / `REFINANCIADO` / `CASTIGADO`.
6. **Renovación/refinanciamiento:** un nuevo crédito puede cancelar el saldo de uno anterior; se desembolsa solo la diferencia. Debe quedar enlazado (`credito_origen_id`).
7. **Canales de pago:** EFECTIVO (cobrador u oficina), YAPE, PLIN, TRANSFERENCIA (con número de operación obligatorio).
8. **Abono parcial o adelantado:** se aplica en este orden: mora → interés de la cuota más antigua → capital de la cuota más antigua → siguientes cuotas. Opción "pago anticipado total" con descuento de interés no devengado (configurable: on/off, porcentaje).

---

## Módulos y funcionalidades

### 1. Clientes
- DNI (validar 8 dígitos), nombres, celular(es), dirección, **zona de cobro**, negocio/actividad, referencia, geolocalización (lat/lng opcional), foto de DNI y del negocio (subida de archivos).
- Aval/garante opcional.
- Historial completo: créditos, pagos, moras, calificación interna.
- **Calificación automática estilo SBS:** Normal (0–8 días de atraso), CPP (9–30), Deficiente (31–60), Dudoso (61–120), Pérdida (>120). Rangos configurables.
- Lista negra con motivo.

### 2. Créditos
- Simulador antes de crear: monto, plazo, frecuencia, fecha de inicio → muestra cuota, total, interés, fecha final, **TEM, TEA y TCEA reales** (calculadas por TIR del flujo).
- Al aprobar: genera el cronograma completo y **descarga automática del PDF del cronograma** (A4) para entregar al cliente.
- Desembolso con medio (efectivo/transferencia) y registro en caja.
- Contrato/pagaré simple en PDF con datos del cliente y del crédito (plantilla editable).
- Alerta visible si la TEA supera el tope configurado (parámetro `tope_tea_referencial`, editable por admin, ver BCRP).

### 3. Cronograma (PDF)
Contenido: logo y datos de la empresa, datos del cliente (DNI, nombre, dirección, negocio, celular), monto, n.º de cuotas, modalidad, fecha de desembolso, código del crédito, tabla (N.º, Fecha, Capital, Interés, Cuota, Saldo), totales, TEA/TCEA, condiciones de mora, firma del cliente y QR de verificación.

### 4. Pagos / Cobranza
- Registro rápido: buscar cliente por nombre o DNI → ver cuotas pendientes → ingresar monto → el sistema aplica el pago automáticamente y muestra la distribución.
- **Comprobante de pago** (ticket 80 mm y A4) con: correlativo (serie-número), fecha y hora, cliente, crédito, monto pagado, distribución (capital/interés/mora), cuotas cubiertas, **saldo anterior y saldo nuevo**, cuotas restantes, cobrador, medio de pago y QR de verificación.
- Botón **"Enviar por WhatsApp"** (link `wa.me` con el resumen y el link público del comprobante).
- Anulación de pago: solo ADMIN, con motivo; nunca se borra (se marca como anulado y se revierte el saldo). Auditoría completa.
- Kardex por crédito: todos los movimientos con saldo corrido.

### 5. Ruta de cobranza (móvil)
- Vista mobile-first para el cobrador: lista del día por **zona** con clientes que deben pagar hoy y los atrasados, ordenados por zona y dirección.
- Marcar: PAGÓ / NO PAGÓ (con motivo: no estaba, sin dinero, promesa de pago con fecha) / PAGO PARCIAL.
- **PWA con modo offline:** cola local (IndexedDB) y sincronización al recuperar conexión, sin duplicar pagos (idempotency key por pago).
- Mapa opcional con la ubicación de los clientes.

### 6. Caja y arqueo
- Apertura de caja con monto inicial, por usuario o cobrador.
- Ingresos (pagos), egresos (desembolsos, gastos con categoría) y transferencias entre cajas.
- **Arqueo de cierre:** conteo por denominación (200, 100, 50, 20, 10, 5, 2, 1, 0.50, 0.20, 0.10) + total Yape/Plin/transferencias → compara contra lo esperado por el sistema → muestra **sobrante/faltante**.
- PDF del cierre de caja con firma.

### 7. Reportes (todos filtrables por fecha, cobrador, zona y estado; exportables a PDF y Excel)
1. **Cartera total:** n.º de créditos, capital colocado, saldo capital, saldo interés, saldo total.
2. **Morosidad:** % de cartera en mora, vencida y en riesgo; aging por tramos (1–8, 9–30, 31–60, 61–120, >120 días).
3. **Cobranza diaria:** programado vs cobrado vs % de efectividad, por cobrador y por zona.
4. **Proyección de cobranza:** lo que se debería cobrar en los próximos 7/30 días.
5. **Colocaciones:** desembolsos por periodo, renovaciones y clientes nuevos.
6. **Rentabilidad:** interés devengado vs cobrado, mora cobrada, mora condonada y castigos.
7. **Ranking de clientes:** mejores pagadores (para renovación) y peores.
8. **Por cliente:** estado de cuenta completo en PDF.
9. **Productividad del cobrador:** clientes visitados, monto cobrado y promesas cumplidas.
10. **Dashboard** con KPIs y gráficos: cartera, mora %, cobranza de hoy, colocación del mes y caja actual.

### 8. Alertas y notificaciones
- Clientes que vencen hoy, atrasados >N días y créditos por terminar (candidatos a renovación).
- Recordatorio de pago por WhatsApp (link generado, sin API de pago en la v1; dejar interfaz preparada para WhatsApp Cloud API o N8N vía webhook).

### 9. Usuarios y seguridad
- Roles: **ADMIN**, **CAJERO/OFICINA**, **COBRADOR**, **ANALISTA (solo lectura)**.
- El cobrador solo ve sus zonas y clientes asignados.
- Auditoría de todas las acciones críticas (crear crédito, pago, anulación, condonación, cambio de parámetros): usuario, IP, fecha, antes/después.
- Los datos personales (DNI, celular) se enmascaran en los listados según el rol.
- Backups automáticos diarios de PostgreSQL (script + cron en docker).

### 10. Configuración
- Datos de la empresa (RUC, razón social, logo, dirección), series de comprobantes, tasas, plazos, tabla de mora, feriados, zonas, denominaciones y tope de TEA referencial.

### 11. Migración desde Excel
- Importador del Excel actual (hojas tipo `LIST` y el directorio de clientes): columnas NOMBRE Y APELLIDOS, N.º CUOTAS, plazo, CUOTA, SALDO ACTUAL, MORA y estado (DIARIO/MORA/VENCIDO), y teléfono/zona del directorio.
- Pantalla de **previsualización y corrección** antes de importar: detectar duplicados por nombre, valores no numéricos ("#", "1/0.5") y filas sin saldo.
- Los créditos importados quedan como "migrados", con el saldo actual como saldo inicial.

---

## Requisitos técnicos
- Lógica financiera en un módulo puro `app/domain/finance.py` (sin dependencias de BD) con **tests unitarios** (pytest) que cubran:
  - Cálculo de cuota, interés y redondeo (caso S/ 3,000, 26 cuotas = 3,300 total).
  - Generación de fechas saltando domingos y feriados.
  - Aplicación de pagos parciales, adelantados y con mora.
  - Cálculo de TEM/TEA/TCEA por TIR.
  - Renovación con saldo anterior.
- Toda la aplicación de pagos dentro de una **transacción** con bloqueo de fila (`SELECT ... FOR UPDATE`) sobre el crédito.
- API REST versionada `/api/v1`, documentada en OpenAPI.
- Paginación, búsqueda y filtros en todos los listados.
- Seed de datos de demo (20 clientes, 30 créditos en distintos estados, pagos de 2 meses).
- README con instalación, variables `.env` de ejemplo y despliegue en Dokploy.

---

## Fases de entrega
1. **Fase 1:** Estructura del monorepo, docker-compose, auth y roles, configuración, clientes.
2. **Fase 2:** Módulo financiero + tests, créditos, simulador, cronograma PDF y contrato.
3. **Fase 3:** Pagos, comprobantes (ticket/A4/QR), kardex, anulaciones y auditoría.
4. **Fase 4:** Caja y arqueo, ruta de cobranza móvil (PWA offline).
5. **Fase 5:** Reportes, dashboard, exportaciones y alertas.
6. **Fase 6:** Importador de Excel, seed, backups y README final.

Antes de empezar: muéstrame el esquema de base de datos (tablas y relaciones) y la estructura de carpetas, y espera mi confirmación.
