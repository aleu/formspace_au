#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/../common.sh"

DEV_ENV="$PROJECT_ROOT/.env.dev"
[[ -f "$DEV_ENV" ]] || die "Run provision/dev/setup.sh first."
[[ -x "$PROJECT_ROOT/.venv/bin/uvicorn" ]] ||
  die "Backend dependencies are missing; run provision/dev/setup.sh first."
command -v npm >/dev/null 2>&1 || die "npm is required to run the frontend."

(
  cd "$PROJECT_ROOT/backend"
  exec env APP_ENV_FILE="$DEV_ENV" "$PROJECT_ROOT/.venv/bin/uvicorn" \
    app.main:app \
    --reload \
    --host 127.0.0.1 \
    --port 8000
) &
backend_pid=$!

(
  cd "$PROJECT_ROOT"
  exec npm run dev --workspace frontend
) &
frontend_pid=$!

cleanup() {
  trap - EXIT INT TERM
  kill "$backend_pid" "$frontend_pid" 2>/dev/null || true
  wait "$backend_pid" 2>/dev/null || true
  wait "$frontend_pid" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

wait -n "$backend_pid" "$frontend_pid"
