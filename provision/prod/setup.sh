#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/../common.sh"

usage() {
  printf 'Usage: %s [--dry-run] <fully-qualified-domain>\n' "$0" >&2
  exit 2
}

dry_run=false
if [[ "${1:-}" == "--dry-run" ]]; then
  dry_run=true
  shift
fi
[[ "$#" -eq 1 ]] || usage

rendered_site=""
service_candidate=""
cleanup() {
  [[ -z "$rendered_site" ]] || rm -f "$rendered_site"
  [[ -z "$service_candidate" ]] || rm -f "$service_candidate"
}
trap cleanup EXIT

server_name="$1"
validate_server_name "$server_name"
require_commands getent mktemp sed sudo
require_resolvable_name "$server_name"

if [[ "$dry_run" == true ]]; then
  rendered_site="$(mktemp)"
  render_nginx_site "$server_name" "$rendered_site"
  if ! validate_nginx_candidate "$rendered_site" true; then
    die "The generated Nginx site configuration did not validate."
  fi
  printf 'Dry run passed: DNS resolves and the generated Nginx site config is valid.\n'
  printf 'This does not test external port forwarding or the ACME challenge.\n'
  exit 0
fi

[[ "$EUID" -ne 0 ]] || die "Run this script as the application user, not as root."
require_commands sudo
[[ "$PROJECT_ROOT" != *" "* ]] ||
  die "Install the project at a path without spaces for systemd compatibility."
sudo -v
sudo apt-get update
sudo apt-get install -y nginx certbot python3-certbot-nginx

rendered_site="$(mktemp)"
render_nginx_site "$server_name" "$rendered_site"
if ! validate_nginx_candidate "$rendered_site" true; then
  die "The generated Nginx site configuration did not validate."
fi

require_commands python3
if [[ ! -x "$PROJECT_ROOT/.venv/bin/python" ]]; then
  python3 -m venv "$PROJECT_ROOT/.venv"
fi
"$PROJECT_ROOT/.venv/bin/python" -m pip install -r "$PROJECT_ROOT/backend/requirements.txt"

PROD_ENV="$PROJECT_ROOT/.env.prod"
if [[ ! -e "$PROD_ENV" ]]; then
  temp_env="$(mktemp "$PROJECT_ROOT/.env.prod.XXXXXX")"
  sed "s/__SERVER_NAME__/$server_name/g" "$SCRIPT_DIR/.env.example" > "$temp_env"
  chmod 600 "$temp_env"
  mv "$temp_env" "$PROD_ENV"
elif ! grep -Fqx "CORS_ORIGINS=https://$server_name" "$PROD_ENV"; then
  die "$PROD_ENV already exists with a different CORS_ORIGINS value; review it before changing domains."
fi
ensure_session_secret "$PROD_ENV"

service_user="$(id -un)"
service_group="$(id -gn)"
mapfile -t data_paths < <(
  resolve_data_paths "$PROD_ENV" "$PROJECT_ROOT/.venv/bin/python" false
)
[[ "${#data_paths[@]}" -eq 3 ]] ||
  die "Could not resolve USERS_FILE, GROUPS_FILE, and MODELS_DIR from $PROD_ENV."
USERS_FILE="${data_paths[0]}"
GROUPS_FILE="${data_paths[1]}"
MODELS_DIR="${data_paths[2]}"
users_dir="$(dirname -- "$USERS_FILE")"
groups_dir="$(dirname -- "$GROUPS_FILE")"

validate_data_directory "$users_dir"
validate_data_directory "$groups_dir"
validate_data_directory "$MODELS_DIR"
for data_path in "$users_dir" "$groups_dir" "$MODELS_DIR"; do
  sudo test ! -L "$data_path" ||
    die "Production data paths must be real directories, not symlinks: $data_path"
done
sudo test ! -L "$GROUPS_FILE" ||
  die "The production groups file must not be a symlink: $GROUPS_FILE"
sudo install -d -o "$service_user" -g "$service_group" -m 0750 \
  "$users_dir" "$groups_dir" "$MODELS_DIR"
sudo find "$MODELS_DIR" -type d \
  -exec chown "$service_user:$service_group" {} + \
  -exec chmod 0750 {} +
sudo find "$MODELS_DIR" -type f \
  -exec chown "$service_user:$service_group" {} + \
  -exec chmod 0640 {} +
sudo test ! -L "$USERS_FILE" ||
  die "The production users file must not be a symlink: $USERS_FILE"
if sudo test -e "$USERS_FILE"; then
  sudo test -f "$USERS_FILE" ||
    die "Expected a regular production users file: $USERS_FILE"
  sudo chown "$service_user:$service_group" "$USERS_FILE"
fi
if sudo test -e "$GROUPS_FILE"; then
  sudo test -f "$GROUPS_FILE" ||
    die "Expected a regular production groups file: $GROUPS_FILE"
  sudo chown "$service_user:$service_group" "$GROUPS_FILE"
fi
ensure_admin_file "$USERS_FILE"
validate_users_file "$PROJECT_ROOT/.venv/bin/python" "$USERS_FILE"
ensure_groups_file "$GROUPS_FILE"
validate_groups_file "$PROJECT_ROOT/.venv/bin/python" "$GROUPS_FILE"
sudo install -d -o root -g root -m 0755 /var/www/formspace

site_available=/etc/nginx/sites-available/formspace
site_enabled=/etc/nginx/sites-enabled/formspace
if sudo test -e "$site_available"; then
  if ! sudo grep -Fq "server_name $server_name;" "$site_available"; then
    rm -f "$rendered_site"
    die "$site_available exists for another server name; refusing to overwrite it."
  fi
else
  sudo install -o root -g root -m 0644 "$rendered_site" "$site_available"
fi
rm -f "$rendered_site"
rendered_site=""

if sudo test -L "$site_enabled"; then
  [[ "$(sudo readlink -f "$site_enabled")" == "$site_available" ]] ||
    die "$site_enabled points to a different configuration; refusing to replace it."
elif sudo test -e "$site_enabled"; then
  die "$site_enabled exists and is not the expected symlink."
else
  sudo ln -s "$site_available" "$site_enabled"
fi

service_file=/etc/systemd/system/formspace-api.service
service_candidate="$(mktemp)"
cat > "$service_candidate" <<EOF
[Unit]
Description=Formspace 3D Viewer API
After=network.target

[Service]
Type=simple
User=$service_user
Group=$service_group
WorkingDirectory=$PROJECT_ROOT/backend
Environment=APP_ENV_FILE=$PROD_ENV
ExecStart=$PROJECT_ROOT/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8001 --workers 1 --proxy-headers --forwarded-allow-ips=127.0.0.1
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF
if sudo test -e "$service_file"; then
  if ! sudo cmp -s "$service_candidate" "$service_file"; then
    die "$service_file differs from the generated unit; review it instead of overwriting."
  fi
else
  sudo install -o root -g root -m 0644 "$service_candidate" "$service_file"
fi
rm -f "$service_candidate"
service_candidate=""

sudo nginx -t
sudo systemctl daemon-reload
sudo systemctl enable --now nginx
sudo systemctl enable --now formspace-api.service
if sudo systemctl list-unit-files --type=timer --no-legend |
  awk '{print $1}' | grep -qx 'certbot.timer'; then
  sudo systemctl enable --now certbot.timer
fi

printf 'Production setup complete for https://%s (HTTP until a certificate is installed).\n' \
  "$server_name"
printf 'Environment: %s (mode 0600)\n' "$PROD_ENV"
printf 'Users file: %s\n' "$USERS_FILE"
printf 'Groups file: %s\n' "$GROUPS_FILE"
printf 'Models directory: %s\n' "$MODELS_DIR"
