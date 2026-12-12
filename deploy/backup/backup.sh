#!/bin/sh
# Backup de PostgreSQL (formato custom, comprimido) + fotos subidas (DNI, negocio, logo).
# Corre todos los días a las 2:00 (cron del contenedor) y a mano con:
#   docker compose exec credidiario-backup sh /backup.sh
# Restaurar: ver restore.sh.
set -eu
STAMP=$(date +%Y%m%d_%H%M%S)
FILE="/backups/${PGDATABASE}_${STAMP}.dump"
pg_dump -Fc -f "$FILE.tmp"
mv "$FILE.tmp" "$FILE"   # un backup a medias nunca queda con nombre válido
echo "[backup] $(date) -> $FILE ($(du -h "$FILE" | cut -f1))"
if [ -d /uploads ]; then
  TAR="/backups/uploads_${STAMP}.tar.gz"
  tar -czf "$TAR.tmp" -C /uploads . && mv "$TAR.tmp" "$TAR"
  echo "[backup] $(date) -> $TAR ($(du -h "$TAR" | cut -f1))"
fi
find /backups \( -name '*.dump' -o -name 'uploads_*.tar.gz' \) -mtime +"${BACKUP_KEEP_DAYS:-14}" -delete
find /backups -name '*.tmp' -mmin +120 -delete
