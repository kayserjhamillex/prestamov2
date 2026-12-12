#!/bin/sh
# Backup diario de PostgreSQL (formato custom, comprimido). Restaurar con:
#   pg_restore -h <host> -U <user> -d <db> --clean --if-exists /backups/<archivo>.dump
set -eu
STAMP=$(date +%Y%m%d_%H%M%S)
FILE="/backups/${PGDATABASE}_${STAMP}.dump"
pg_dump -Fc -f "$FILE"
echo "[backup] $(date) -> $FILE ($(du -h "$FILE" | cut -f1))"
find /backups -name '*.dump' -mtime +"${BACKUP_KEEP_DAYS:-14}" -delete
