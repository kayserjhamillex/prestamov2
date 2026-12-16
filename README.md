# CrediDiario

Sistema de créditos diarios para una financiera de Huancayo: clientes, créditos con cronograma, cobranza en campo (también sin señal), caja con arqueo, comprobantes, reportes y alertas por WhatsApp. Reemplaza el control en Excel (`arqueodddd11.xlsx`) y reproduce sus cálculos.

- **Backend:** FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16, WeasyPrint (PDF) y openpyxl (Excel).
- **Frontend:** React 18, Vite, TypeScript y Tailwind. Se instala en el celular del cobrador (PWA).
- **Despliegue:** Docker Compose, listo para Dokploy.

Las reglas de negocio, el esquema de la base de datos y las decisiones de diseño están en [`docs/ARQUITECTURA.md`](docs/ARQUITECTURA.md).

## Roles

| Rol | Puede |
|---|---|
| ADMIN | Todo: configuración, usuarios, anulaciones, condonaciones, castigos, importación del Excel |
| CAJERO | Créditos, pagos, caja de oficina, reportes |
| COBRADOR | Su ruta y sus zonas: cobrar, registrar visitas, su caja. Ve DNI y celular enmascarados en los listados |
| ANALISTA | Consulta y reportes (incluida rentabilidad), sin registrar operaciones |

## Desarrollo local

Requisitos: Python 3.12, Node 20 y Docker (para PostgreSQL).

```bash
# Base de datos de desarrollo
docker run -d --name credidiario-dev-db -p 55432:5432 \
  -e POSTGRES_USER=credidiario -e POSTGRES_PASSWORD=credidiario -e POSTGRES_DB=credidiario postgres:16-alpine

# Backend (http://localhost:8000/docs)
cd backend
python -m venv .venv && .venv/Scripts/pip install -r requirements-dev.txt   # Linux/Mac: .venv/bin/pip
cp ../.env.example .env        # ajuste DATABASE_URL=postgresql+psycopg://credidiario:credidiario@localhost:55432/credidiario y ENV=development
.venv/Scripts/alembic upgrade head
.venv/Scripts/python -m app.cli init     # valores por defecto + usuario admin
.venv/Scripts/python -m app.cli seed     # opcional: datos de demostración
.venv/Scripts/uvicorn app.main:app --reload

# Frontend (http://localhost:5173, usa el proxy de Vite hacia :8000)
cd frontend && npm install && npm run dev
```

**PDF en Windows:** WeasyPrint necesita librerías de Linux (Pango/Cairo). Para que contratos, cronogramas, comprobantes y reportes salgan en PDF real, corra la API de desarrollo en Docker, con la misma imagen de producción, en lugar de `uvicorn` local:

```bash
docker compose -f docker-compose.dev.yml up -d --build   # API en http://localhost:8000, recarga al editar backend/app
docker compose -f docker-compose.dev.yml logs -f
docker compose -f docker-compose.dev.yml down
```

Usa `backend/.env` y la base `credidiario-dev-db`. Si aun así la API corre sin esas librerías, la app abre la versión para imprimir del documento.

### Datos de demostración

`python -m app.cli seed` crea:

- 4 zonas de Huancayo, 2 cobradores, un cajero y un analista. La clave de todos es `Demo1234*`.
- 20 clientes ficticios y 30 créditos con unos 2 meses de pagos: puntuales, irregulares, morosos, cancelaciones anticipadas y renovaciones.

Para cargar una base de pruebas desde Dokploy, usa el procedimiento de **Acceso inicial y datos de prueba**.

### Tests

```bash
cd backend
.venv/Scripts/python -m pytest                     # SQLite en memoria (rápido)
TEST_DATABASE_URL=postgresql+psycopg://credidiario:credidiario@localhost:55432/credidiario_test \
  .venv/Scripts/python -m pytest                   # PostgreSQL real (incluye pruebas de concurrencia)
.venv/Scripts/ruff check app tests
cd ../frontend && npm run build                    # incluye el chequeo de tipos
```

## Evidencia de cobro

Al registrar un pago desde **Cobrar** o **Ruta de cobranza**, puede adjuntar una imagen JPG, PNG o WEBP de hasta 5 MB. En la ruta sin señal, la imagen se conserva en la misma cola que el pago. La evidencia se consulta desde **Pagos → Ver recibo → Ver evidencia** con un usuario autorizado. Se guarda con el pago en PostgreSQL y se incluye en el respaldo de la base de datos.

## Migrar desde el Excel

Menú **Importar Excel** (solo ADMIN).

1. Suba el `.xlsx`. Se usa la hoja con las columnas «NOMBRE Y APELLIDOS» y «SALDO ACTUAL»; si hay varias, por ejemplo una `COPIA` antigua, se toma la de fecha más reciente. El teléfono y la referencia de cobro salen de las hojas de contactos (`Hoja3` y `Hoja5`).
2. Revise la tabla:
   - Las filas con error vienen excluidas: corrija el plazo, la cuota o el saldo y vuelva a marcarlas.
   - Las advertencias señalan, entre otras cosas, la mora del Excel (no se migra), el grupo MORA, la falta de celular, plazos ampliados y nombres con la Ñ dañada.
   - Puede asignar zonas a varias filas a la vez.
3. Elija la fecha de la primera cuota a cobrar y el cobrador, y confirme.
   - Todo se guarda en una sola operación: si algo falla, no se importa nada.
   - Cada crédito migrado lleva el código `MG…`. Las cuotas ya pagadas se calculan con `saldo ÷ cuota` y quedan marcadas como pagadas. La mora empieza a correr desde la fecha elegida.
4. Un nombre repetido en el archivo se importa como un solo cliente con dos créditos. Un cliente que ya tiene un crédito activo en el sistema se rechaza, así que reimportar el mismo archivo no duplica nada.

Después de migrar, complete el DNI de cada cliente en su ficha: el Excel no lo tiene.

## Despliegue en Dokploy

Se usa `docker-compose.dokploy.yml`, preparado para un servidor **compartido** con otros proyectos:

- Todos los servicios, redes, volúmenes y routers de Traefik llevan el prefijo `credidiario-`.
- Traefik dirige el dominio al puerto interno `3122` de `credidiario-nginx`. El proxy sirve el frontend desde `credidiario-web:3122` y reenvía `/api/` a `credidiario-api:8000`.
- Solo el proxy entra a `dokploy-network` en el Compose. El frontend, la API y la base de datos se comunican por `credidiario-internal`. Si Dokploy asigna el dominio al frontend, el propio frontend reenvía `/api/` al backend.
- Traefik emite el certificado HTTPS (Let's Encrypt) y redirige HTTP a HTTPS.

### Pasos

1. Apunte el dominio (registro A) a la IP del servidor.
2. En Dokploy cree un servicio **Compose**: proveedor Git o GitHub, el repositorio y la rama, y en **Compose Path** ponga `./docker-compose.dokploy.yml`.
3. En **Environment** pegue las variables siguientes. Genere las claves con `openssl rand -hex 32` y no las suba al repositorio.

   ```env
   DOMAIN=credito.midominio.pe
   POSTGRES_PASSWORD=<clave larga>
   JWT_SECRET=<openssl rand -hex 32>
   FIRST_ADMIN_USERNAME=admin
   FIRST_ADMIN_PASSWORD=<clave inicial; cámbiela al entrar>
   WEBHOOK_SECRET=<opcional: firma de recordatorios a N8N / WhatsApp>
   BACKUP_KEEP_DAYS=14
   ```

   Si falta una variable obligatoria, el despliegue se detiene con el mensaje «Defina …».
4. Pulse **Deploy** y revise el log: primero que el clone tenga el último commit y luego el build. Al arrancar, la API aplica las migraciones y crea el administrador.
5. Verifique desde fuera:

   ```bash
   curl -sI https://credito.midominio.pe | head -1          # 200
   curl -s  https://credito.midominio.pe/api/health          # {"status":"ok"}
   curl -s  https://credito.midominio.pe/api/v1/auth/me -w ' %{http_code}\n'   # 401: es esta API y no la de otro stack
   ```
6. Entre con el administrador, cambie su clave y complete **Configuración**: empresa, logo, plazos, tasas, feriados y series de comprobantes. Luego importe el Excel.

La app se instala en el celular desde el navegador, con «Agregar a pantalla de inicio». Requiere HTTPS, así que funciona con el dominio y no con una IP.

### Acceso inicial y datos de prueba

El arranque ejecuta `alembic upgrade head` y crea el administrador con `FIRST_ADMIN_USERNAME` y `FIRST_ADMIN_PASSWORD` cuando la base todavía no contiene un administrador. Si la cuenta ya existe, esas variables no cambian su contraseña. Para ingresar usa el usuario configurado, `admin` si mantuviste el valor inicial.

Para iniciar desde una base limpia en Dokploy, elige un nombre de volumen nuevo y exclusivo del servicio y habilita la carga de pruebas:

```env
CREDIDIARIO_POSTGRES_VOLUME=cobranzas-diarias-frontend-ika9gr_credidiario_prueba_v1
SEED_DEMO_ON_START=true
```

Conserva `POSTGRES_PASSWORD`, el dominio, el secreto JWT y las credenciales iniciales del administrador. La API y los respaldos siguen usando el servicio interno `credidiario-db`. PostgreSQL inicializa el volumen nuevo y el arranque aplica las migraciones, crea el administrador y ejecuta el seed. El volumen anterior queda disponible. Si omites `CREDIDIARIO_POSTGRES_VOLUME`, el Compose vuelve a usar el volumen original del proyecto.

La carga inicial genera los usuarios `cobrador1`, `cobrador2`, `cajero` y `analista` con la clave descrita en **Datos de demostración**. Los siguientes arranques omiten la carga cuando ya hay clientes o movimientos de caja. Después de verificar los datos, puedes poner `SEED_DEMO_ON_START=false` y conservar el nombre del volumen nuevo.

### Problemas frecuentes

- **El ingreso muestra un error y `/api/health` devuelve HTML:** comprueba que `DOMAIN` corresponda al dominio público, que el despliegue use `credidiario-nginx` en el puerto `3122` y que el endpoint responda en JSON. Revisa el enrutamiento antes de modificar las cuentas o los datos.

- **Sigue mostrando la versión anterior:** el clone de Dokploy puede estar atrasado. Revise `git -C /etc/dokploy/compose/<app>/code log -1`. Si el build salió todo `CACHED` con código nuevo, haga `fetch` + `reset --hard origin/<rama>` y vuelva a desplegar.
- **El dominio responde otra aplicación o da 404:** otro stack del servidor usa el mismo dominio o nombres genéricos de servicio. Busque quién declara la regla `Host(...)` con `docker ps` y las labels de Traefik.
- **La auditoría registra siempre la misma IP:** nginx solo confía en `X-Forwarded-For` cuando viene de redes privadas (Traefik). Si su Traefik está en otra red, agregue su rango en `deploy/nginx/default.conf` (`set_real_ip_from`).

## Backups

El servicio `credidiario-backup` respalda todos los días a las 2:00 (hora de Lima) la base de datos (`.dump`) y las fotos de DNI, negocio y logo (`uploads_*.tar.gz`). Los guarda en el volumen `credidiario_backups` y conserva 14 días (`BACKUP_KEEP_DAYS`).

```bash
docker compose exec credidiario-backup sh /backup.sh       # backup manual
docker compose exec credidiario-backup ls -lh /backups      # listar
```

En Dokploy ejecute estos comandos dentro de `/etc/dokploy/compose/<app>/code` y agregue `-f docker-compose.dokploy.yml -p <appName>`.

**Copia fuera del servidor:** el volumen vive en el mismo disco que la base de datos, así que si se pierde el servidor se pierden ambos. Copie `/backups` a otro lugar con regularidad. Un ejemplo es un cron en el servidor con `rclone copy` hacia Google Drive o S3. También puede usar los backups programados de volúmenes de Dokploy.

### Restaurar

```bash
docker compose stop credidiario-api                                   # que nadie escriba
docker compose exec credidiario-backup sh /restore.sh credidiario_20261212_020000.dump \
    uploads_20261212_020000.tar.gz --confirmar                        # el .tar.gz es opcional
docker compose start credidiario-api                                  # aplica migraciones pendientes
```

`restore.sh`:

- Sin `--confirmar` no hace nada.
- Se niega a restaurar si hay conexiones abiertas.
- Antes de restaurar guarda un backup del estado actual, para poder deshacerlo.
- Restaura en una sola transacción.

Pruebe una restauración en una copia de vez en cuando: un backup que nunca se restauró no está comprobado.

## Estructura

```
backend/   API FastAPI (app/api, app/services, app/domain = cálculo financiero puro, app/models), migraciones y tests
frontend/  React + Vite (src/features/<módulo>), service worker y manifest de la PWA
deploy/    nginx (proxy) y scripts de backup/restore
docs/      ARQUITECTURA.md
docker-compose.yml          entorno con puerto publicado (8080) para un servidor propio o pruebas
docker-compose.dokploy.yml  despliegue en Dokploy compartido
```
