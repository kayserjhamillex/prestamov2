#!/bin/sh
# Restaura un backup de la base de datos (y opcionalmente las fotos).
#
#   1. Detenga la API para que nadie escriba durante la restauración:
#        docker compose stop credidiario-api
#   2. Liste los backups disponibles:
#        docker compose exec credidiario-backup ls -lh /backups
#   3. Restaure (antes se guarda automáticamente un backup del estado actual):
#        docker compose exec credidiario-backup sh /restore.sh credidiario_20261212_020000.dump --confirmar
#      Para restaurar también las fotos agregue el tar del mismo día:
#        ... sh /restore.sh credidiario_20261212_020000.dump uploads_20261212_020000.tar.gz --confirmar
#   4. Vuelva a levantar la API (aplica migraciones pendientes al arrancar):
#        docker compose start credidiario-api
set -eu
DUMP=""; TAR=""; OK=""
for a in "$@"; do
  case "$a" in
    --confirmar) OK=1 ;;
    *.dump) DUMP="/backups/$(basename "$a")" ;;
    *.tar.gz) TAR="/backups/$(basename "$a")" ;;
    *) echo "Argumento no reconocido: $a"; exit 2 ;;
  esac
done
[ -n "$DUMP" ] || { echo "Indique el archivo .dump a restaurar (ls /backups)"; exit 2; }
[ -f "$DUMP" ] || { echo "No existe $DUMP"; exit 2; }
[ -z "$TAR" ] || [ -f "$TAR" ] || { echo "No existe $TAR"; exit 2; }
pg_restore -l "$DUMP" > /dev/null || { echo "$DUMP no es un backup válido"; exit 2; }
if [ -z "$OK" ]; then
  echo "Esto REEMPLAZA la base '${PGDATABASE}' por $DUMP. Repita el comando agregando --confirmar."
  exit 1
fi
ACTIVAS=$(psql -tAc "select count(*) from pg_stat_activity where datname = current_database() and pid <> pg_backend_pid()")
if [ "$ACTIVAS" -gt 0 ]; then
  echo "Hay $ACTIVAS conexión(es) abiertas: detenga la API primero (docker compose stop credidiario-api)."
  exit 1
fi
echo "[restore] Guardando backup previo del estado actual…"
sh /backup.sh
echo "[restore] Restaurando $DUMP…"
pg_restore --clean --if-exists --no-owner --single-transaction -d "$PGDATABASE" "$DUMP"
if [ -n "$TAR" ]; then
  [ -w /uploads ] || { echo "/uploads es de solo lectura: no se restauraron las fotos"; exit 1; }
  echo "[restore] Restaurando fotos desde $TAR…"
  find /uploads -mindepth 1 -delete
  tar -xzf "$TAR" -C /uploads
fi
echo "[restore] Listo. Levante la API: docker compose start credidiario-api"
