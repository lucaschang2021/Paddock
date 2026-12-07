#!/usr/bin/env bash
# Preflight-checked deployment helper for Paddock Event Radar v1.2 Linux VPS HTTPS stack.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
COMPOSE_FILE="${REPO_ROOT}/infra/compose.vps-https.yaml"
ENV_FILE="${PADDOCK_ENV_FILE:-/etc/paddock/.env.vps}"

if [[ ! -f "${ENV_FILE}" ]]; then
  echo "[deploy_vps] ERROR: Out-of-band env file missing: ${ENV_FILE}" >&2
  echo "Copy infra/.env.staging.example or infra/.env.vps.example to ${ENV_FILE} with chmod 600." >&2
  exit 1
fi

if grep -qE "REPLACE_WITH_|changeme|<password>" "${ENV_FILE}"; then
  echo "[deploy_vps] ERROR: Placeholder password detected in ${ENV_FILE}" >&2
  exit 1
fi

if grep -qiE "^PADDOCK_BROWSER_DYNAMIC_ENABLED=true" "${ENV_FILE}"; then
  echo "[deploy_vps] ERROR: WP-3 dynamic browser must remain disabled (false)" >&2
  exit 1
fi

echo "[deploy_vps] Validating Docker Compose config..."
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" config --quiet

echo "[deploy_vps] Building and starting PostgreSQL 16, API, Continuous Scheduler, and Caddy..."
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" up -d --build --remove-orphans

echo "[deploy_vps] Waiting for internal API readiness..."
for i in $(seq 1 30); do
  if docker exec paddock-vps-api python -c \
    "import sys, urllib.request; r = urllib.request.urlopen('http://127.0.0.1:8010/health/ready', timeout=2); sys.exit(0 if r.status == 200 else 1)" >/dev/null 2>&1; then
    echo "[deploy_vps] Staging API ready! Checking scheduler health..."
    docker exec paddock-vps-api python -c \
      "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8010/v1/scheduler/health', timeout=2).read().decode())"
    exit 0
  fi
  sleep 2
done

echo "[deploy_vps] ERROR: Staging API failed readiness probe within 60s" >&2
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" logs --tail=50 paddock-api paddock-scheduler caddy
exit 1
