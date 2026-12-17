#!/usr/bin/env bash
set -euo pipefail

PROVISION_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "$PROVISION_DIR/.." && pwd)"

die() {
  printf 'Error: %s\n' "$*" >&2
  exit 1
}

require_commands() {
  local command_name
  for command_name in "$@"; do
    command -v "$command_name" >/dev/null 2>&1 ||
      die "Required command not found: $command_name"
  done
}

validate_server_name() {
  local server_name="$1"
  local label_pattern='[[:alnum:]]([[:alnum:]-]{0,61}[[:alnum:]])?'

  [[ "${#server_name}" -le 253 ]] ||
    die "Server name is too long: $server_name"
  [[ "$server_name" =~ ^(${label_pattern}\.)+${label_pattern}$ ]] ||
    die "Use a fully qualified DNS name (ASCII or punycode): $server_name"
}

require_resolvable_name() {
  local server_name="$1"
  getent ahosts "$server_name" >/dev/null 2>&1 ||
    die "$server_name does not currently resolve. Configure DNS, then retry."
}

ensure_session_secret() {
  local env_file="$1"
  local secret

  [[ -f "$env_file" && ! -L "$env_file" ]] ||
    die "Expected a regular environment file: $env_file"

  secret="$(sed -n 's/^SESSION_SECRET=//p' "$env_file" | head -n 1)"
  if [[ -z "$secret" || "$secret" == "replace-this-with-a-long-random-secret" ]]; then
    require_commands openssl
    secret="$(openssl rand -hex 32)"
    sed -i "s/^SESSION_SECRET=.*/SESSION_SECRET=$secret/" "$env_file"
  elif [[ "${#secret}" -lt 32 ]]; then
    die "SESSION_SECRET in $env_file must contain at least 32 characters."
  fi

  chmod 600 "$env_file"
}

ensure_admin_file() {
  local users_file="$1"

  if [[ ! -e "$users_file" ]]; then
    (umask 077; printf '{\n  "version": 1,\n  "users": [\n    {\n      "username": "admin",\n      "role": "admin",\n      "usergroup": "",\n      "password_hash": ""\n    }\n  ]\n}\n' > "$users_file")
  fi

  [[ -f "$users_file" && ! -L "$users_file" ]] ||
    die "Expected a regular users file: $users_file"
  chmod 600 "$users_file"
}

validate_users_file() {
  local python_executable="$1"
  local users_file="$2"

  if ! PYTHONPATH="$PROJECT_ROOT/backend" "$python_executable" - "$users_file" <<'PY'
import json
import sys
from pathlib import Path

from app.user_storage import parse_users_document

try:
    with Path(sys.argv[1]).open("r", encoding="utf-8") as file:
        parse_users_document(json.load(file))
except (OSError, UnicodeError, ValueError):
    sys.exit(1)
PY
  then
    die "$users_file must be a valid version 1 JSON users file."
  fi
}

render_nginx_site() {
  local server_name="$1"
  local output_file="$2"
  local template="$PROVISION_DIR/prod/nginx.cfg"

  sed "s/__SERVER_NAME__/$server_name/g" "$template" > "$output_file"
}

validate_nginx_candidate() {
  local site_file="$1"
  local main_config
  local status

  require_commands nginx
  [[ -f /etc/nginx/mime.types ]] ||
    die "Nginx mime.types is missing; install Nginx before validating the site."

  main_config="$(mktemp)"
  cat > "$main_config" <<EOF
worker_processes 1;
pid /tmp/formspace-nginx-validation-$$.pid;
error_log stderr;
events {
    worker_connections 64;
}
http {
    include /etc/nginx/mime.types;
    access_log off;
    client_body_temp_path /tmp;
    include $site_file;
}
EOF

  if nginx -t -q -c "$main_config"; then
    status=0
  else
    status=$?
  fi
  rm -f "$main_config"
  return "$status"
}
