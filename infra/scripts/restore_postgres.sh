#!/usr/bin/env bash
# Verified PostgreSQL 16 restore script (checksum verification + pg_restore + schema sanity check).
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <backup_file.dump> [target_db]" >&2
  exit 2
fi

DUMP_FILE="$1"
TARGET_DB="${2:-${POSTGRES_DB:-paddock_staging}}"
CONTAINER_NAME="${PADDOCK_PG_CONTAINER:-paddock-vps-pg16}"
PG_USER="${POSTGRES_USER:-paddock}"
SHA_FILE="${DUMP_FILE}.sha256"

if [[ ! -f "${DUMP_FILE}" ]]; then
  echo "[restore_postgres] ERROR: Dump file not found: ${DUMP_FILE}" >&2
  exit 1
fi

if [[ -f "${SHA_FILE}" ]]; then
  echo "[restore_postgres] Verifying SHA-256 checksum..."
  sha256sum -c "${SHA_FILE}"
fi

echo "[restore_postgres] Ensuring target database ${TARGET_DB} exists..."
docker exec "${CONTAINER_NAME}" psql -U "${PG_USER}" -d postgres -tAc \
  "SELECT 1 FROM pg_database WHERE datname='${TARGET_DB}'" | grep -q 1 || \
  docker exec "${CONTAINER_NAME}" createdb -U "${PG_USER}" "${TARGET_DB}"

echo "[restore_postgres] Restoring ${DUMP_FILE} into ${TARGET_DB}..."
docker exec -i "${CONTAINER_NAME}" pg_restore \
  -U "${PG_USER}" \
  -d "${TARGET_DB}" \
  --clean \
  --if-exists \
  --no-owner \
  --no-acl < "${DUMP_FILE}"

echo "[restore_postgres] Verifying restored Alembic revision and core table counts..."
docker exec "${CONTAINER_NAME}" psql -U "${PG_USER}" -d "${TARGET_DB}" -v ON_ERROR_STOP=1 -c \
  "SELECT version_num FROM alembic_version; SELECT count(*) AS events FROM paddock.event; SELECT count(*) AS sources FROM paddock.source;"

echo "[restore_postgres] OK: Restored and verified ${TARGET_DB}"
