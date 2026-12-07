#!/usr/bin/env bash
# Automated PostgreSQL 16 custom-format backup with SHA-256 verification and retention pruning.
set -euo pipefail

CONTAINER_NAME="${PADDOCK_PG_CONTAINER:-paddock-vps-pg16}"
PG_USER="${POSTGRES_USER:-paddock}"
PG_DB="${POSTGRES_DB:-paddock_staging}"
BACKUP_DIR="${PADDOCK_BACKUP_DIR:-/var/backups/paddock}"
RETENTION_DAYS="${PADDOCK_BACKUP_RETENTION_DAYS:-14}"

mkdir -p "${BACKUP_DIR}"
chmod 700 "${BACKUP_DIR}"

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${BACKUP_DIR}/${PG_DB}_${STAMP}.dump"
SHA_FILE="${OUT_FILE}.sha256"

echo "[backup_postgres] Creating pg_dump backup of ${PG_DB} from container ${CONTAINER_NAME}..."
docker exec "${CONTAINER_NAME}" pg_dump -U "${PG_USER}" -d "${PG_DB}" -Fc --no-owner --no-acl > "${OUT_FILE}"

if [[ ! -s "${OUT_FILE}" ]]; then
  echo "[backup_postgres] ERROR: Backup file ${OUT_FILE} is empty!" >&2
  exit 1
fi

sha256sum "${OUT_FILE}" > "${SHA_FILE}"
sha256sum -c "${SHA_FILE}" >/dev/null
chmod 600 "${OUT_FILE}" "${SHA_FILE}"

echo "[backup_postgres] Pruning backups older than ${RETENTION_DAYS} days in ${BACKUP_DIR}..."
find "${BACKUP_DIR}" -maxdepth 1 -type f \( -name "${PG_DB}_*.dump" -o -name "${PG_DB}_*.dump.sha256" \) -mtime +"${RETENTION_DAYS}" -delete

echo "[backup_postgres] OK: ${OUT_FILE} ($(wc -c < "${OUT_FILE}") bytes)"
