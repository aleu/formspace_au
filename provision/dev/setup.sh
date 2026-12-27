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
  die "Could not resolve USERS_FILE, GROUPS_FILE, and MODELS_DIR from $DEV_ENV."
USERS_FILE="${data_paths[0]}"
GROUPS_FILE="${data_paths[1]}"
MODELS_DIR="${data_paths[2]}"
groups_dir="$(dirname -- "$GROUPS_FILE")"
canonical_groups_dir="$(realpath -m -- "$groups_dir")"

validate_data_directory "$groups_dir" true
validate_data_directory "$MODELS_DIR"
[[ ! -L "$groups_dir" && ! -L "$MODELS_DIR" ]] ||
  die "The groups-file parent and models paths must be real directories, not symlinks."
[[ ! -L "$GROUPS_FILE" ]] ||
  die "The groups file must not be a symlink."
mkdir -p "$groups_dir" "$MODELS_DIR"
if [[ "$canonical_groups_dir" != "$PROJECT_ROOT" ]]; then
  chmod 750 "$groups_dir"
fi
chmod 750 "$MODELS_DIR"
ensure_admin_file "$USERS_FILE"
validate_users_file "$PROJECT_ROOT/.venv/bin/python" "$USERS_FILE"
ensure_groups_file "$GROUPS_FILE"
validate_groups_file "$PROJECT_ROOT/.venv/bin/python" "$GROUPS_FILE"

printf 'Development environment is ready.\n'
printf 'Environment: %s\n' "$DEV_ENV"
printf 'The initial admin account is provisioned in %s; set its password through Sign up.\n' \
  "$USERS_FILE"
