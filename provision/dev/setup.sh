#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/../common.sh"

require_commands python3
command -v npm >/dev/null 2>&1 || die "npm is required to set up the development frontend."

DEV_ENV="$PROJECT_ROOT/.env.dev"
if [[ ! -e "$DEV_ENV" ]]; then
  cp "$SCRIPT_DIR/.env.example" "$DEV_ENV"
fi
ensure_session_secret "$DEV_ENV"

if [[ ! -x "$PROJECT_ROOT/.venv/bin/python" ]]; then
  python3 -m venv "$PROJECT_ROOT/.venv"
fi
"$PROJECT_ROOT/.venv/bin/python" -m pip install -r "$PROJECT_ROOT/backend/requirements-dev.txt"

mapfile -t data_paths < <(
  resolve_data_paths "$DEV_ENV" "$PROJECT_ROOT/.venv/bin/python"
)
[[ "${#data_paths[@]}" -eq 3 ]] ||
  die "Could not resolve USERS_FILE, GROUPS_DIR, and MODELS_DIR from $DEV_ENV."
USERS_FILE="${data_paths[0]}"
GROUPS_DIR="${data_paths[1]}"
MODELS_DIR="${data_paths[2]}"

validate_data_directory "$GROUPS_DIR"
validate_data_directory "$MODELS_DIR"
mkdir -p "$GROUPS_DIR" "$MODELS_DIR"
[[ ! -L "$GROUPS_DIR" && ! -L "$MODELS_DIR" ]] ||
  die "The groups and models paths must be real directories, not symlinks."
[[ ! -L "$GROUPS_DIR/demo" ]] ||
  die "The demo group path must be a real directory, not a symlink."
mkdir -p "$GROUPS_DIR/demo"
chmod 750 "$GROUPS_DIR" "$GROUPS_DIR/demo" "$MODELS_DIR"
ensure_admin_file "$USERS_FILE"
validate_users_file "$PROJECT_ROOT/.venv/bin/python" "$USERS_FILE"

printf 'Development environment is ready.\n'
printf 'Environment: %s\n' "$DEV_ENV"
printf 'The initial admin account is provisioned in %s; set its password through Sign up.\n' \
  "$USERS_FILE"
