#!/usr/bin/env bash
# Run every service as a local process against local Postgres + Redis (no Docker).
# Prereqs: databases <svc>_db owned by insurance/insurance, redis on 6379, `make install`.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PG="${PG_URL:-postgresql+psycopg://insurance:insurance@localhost:5432}"
export REDIS_URL="${REDIS_URL:-redis://localhost:6379/0}"
export AUTH_JWKS_URL="http://localhost:8001/auth/.well-known/jwks.json"
export CUSTOMER_SERVICE_URL=http://localhost:8002 PREMIUM_SERVICE_URL=http://localhost:8003 POLICY_SERVICE_URL=http://localhost:8004
mkdir -p "$ROOT/.run"
declare -A PORTS=([auth]=8001 [customer]=8002 [premium]=8003 [policy]=8004 [payment]=8005 [notification]=8006 [admin]=8007 [document]=8008 [claims]=8009)
for s in "${!PORTS[@]}"; do
  (
    cd "$ROOT/services/$s-service"
    export DATABASE_URL="$PG/${s}_db" SERVICE_NAME="$s-service"
    if [ "$s" = auth ]; then export BOOTSTRAP_ADMIN_EMAIL="${BOOTSTRAP_ADMIN_EMAIL:-admin@insuranext.example}" BOOTSTRAP_ADMIN_PASSWORD="${BOOTSTRAP_ADMIN_PASSWORD:-ChangeMe-Admin1}"; fi
    alembic upgrade head
    exec uvicorn app.main:create_app --factory --host 127.0.0.1 --port "${PORTS[$s]}"
  ) > "$ROOT/.run/$s.log" 2>&1 &
  echo $! > "$ROOT/.run/$s.pid"
done
sleep 3
(
  cd "$ROOT/services/gateway"
  export ROUTES='{"auth":"http://localhost:8001","customers":"http://localhost:8002","premium":"http://localhost:8003","quotes":"http://localhost:8004","policies":"http://localhost:8004","payments":"http://localhost:8005","notifications":"http://localhost:8006","admin":"http://localhost:8007","documents":"http://localhost:8008","claims":"http://localhost:8009"}'
  exec uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8080
) > "$ROOT/.run/gateway.log" 2>&1 &
echo $! > "$ROOT/.run/gateway.pid"
echo "Gateway on http://localhost:8080 – logs in .run/  – stop with scripts/stop_local.sh"
