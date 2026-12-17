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

mkdir -p "$PROJECT_ROOT/groups" "$PROJECT_ROOT/models"
[[ ! -L "$PROJECT_ROOT/groups" && ! -L "$PROJECT_ROOT/models" ]] ||
  die "The groups and models paths must be real directories, not symlinks."
[[ ! -L "$PROJECT_ROOT/groups/demo" ]] ||
  die "The demo group path must be a real directory, not a symlink."
mkdir -p "$PROJECT_ROOT/groups/demo"
chmod 750 "$PROJECT_ROOT/groups" "$PROJECT_ROOT/groups/demo" "$PROJECT_ROOT/models"

if [[ ! -x "$PROJECT_ROOT/.venv/bin/python" ]]; then
  python3 -m venv "$PROJECT_ROOT/.venv"
fi
"$PROJECT_ROOT/.venv/bin/python" -m pip install -r "$PROJECT_ROOT/backend/requirements-dev.txt"
ensure_admin_file "$PROJECT_ROOT/.users"
validate_users_file "$PROJECT_ROOT/.venv/bin/python" "$PROJECT_ROOT/.users"

printf 'Development environment is ready.\n'
printf 'Environment: %s\n' "$DEV_ENV"
printf 'The initial admin account is provisioned in %s; set its password through Sign up.\n' \
  "$PROJECT_ROOT/.users"
