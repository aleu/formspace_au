#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/../common.sh"

usage() {
  printf 'Usage: %s\n' "$0" >&2
  exit 2
}

[[ "$#" -eq 0 ]] || usage
[[ "$EUID" -ne 0 ]] || die "Run this script as the application user, not as root."
[[ "$PROJECT_ROOT" != *" "* ]] ||
  die "Install the project at a path without spaces for systemd compatibility."

require_commands python3 curl sudo mktemp sed
detected_ip="$(curl -4 -s https://api.ipify.org)" ||
  die "Could not detect the public IPv4 address."
staging_ip="$(python3 - "$detected_ip" <<'PY'
import ipaddress
import sys

try:
    address = ipaddress.ip_address(sys.argv[1])
except ValueError:
    raise SystemExit("Use a valid IPv4 address for staging.")

if address.version != 4:
    raise SystemExit("Staging currently supports an IPv4 address.")

print(address)
PY
)" || die "api.ipify.org returned an invalid IPv4 address: $detected_ip"
printf 'Detected staging public IPv4 address: %s\n' "$staging_ip"

STAGING_ENV="$PROJECT_ROOT/.env.staging"
expected_cors="CORS_ORIGINS=https://localhost,https://127.0.0.1,https://$staging_ip"
if [[ ! -e "$STAGING_ENV" ]]; then
  temp_env="$(mktemp "$PROJECT_ROOT/.env.staging.XXXXXX")"
  sed "s/__STAGING_IP__/$staging_ip/g" "$SCRIPT_DIR/.env.example" > "$temp_env"
  chmod 600 "$temp_env"
  mv "$temp_env" "$STAGING_ENV"
elif grep -q '^CORS_ORIGINS=' "$STAGING_ENV"; then
  sed -i "s|^CORS_ORIGINS=.*|$expected_cors|" "$STAGING_ENV"
  chmod 600 "$STAGING_ENV"
else
  die "$STAGING_ENV is missing CORS_ORIGINS; review it before rerunning staging setup."
fi
ensure_session_secret "$STAGING_ENV"

sudo -v
sudo apt-get update
sudo apt-get install -y nginx mkcert libnss3-tools

mkcert -install

certificate_directory="$(mktemp -d)"
rendered_site="$(mktemp)"
service_candidate="$(mktemp)"
cleanup() {
  [[ -z "$rendered_site" ]] || rm -f "$rendered_site"
  [[ -z "$service_candidate" ]] || rm -f "$service_candidate"
  if [[ -n "$certificate_directory" ]]; then
    rm -f "$certificate_directory/staging.crt" "$certificate_directory/staging.key"
    rmdir "$certificate_directory"
  fi
}
trap cleanup EXIT

mkcert \
  -cert-file "$certificate_directory/staging.crt" \
  -key-file "$certificate_directory/staging.key" \
  localhost 127.0.0.1 "$staging_ip"

sudo install -d -o root -g root -m 0755 /etc/formspace-staging/tls
sudo install -o root -g root -m 0644 \
  "$certificate_directory/staging.crt" /etc/formspace-staging/tls/staging.crt
sudo install -o root -g root -m 0600 \
  "$certificate_directory/staging.key" /etc/formspace-staging/tls/staging.key

sed "s/__STAGING_IP__/$staging_ip/g" "$SCRIPT_DIR/nginx.cfg" > "$rendered_site"
if ! validate_nginx_candidate "$rendered_site" true; then
  die "The generated staging Nginx site configuration did not validate."
fi

require_commands python3
if [[ ! -x "$PROJECT_ROOT/.venv/bin/python" ]]; then
  python3 -m venv "$PROJECT_ROOT/.venv"
fi
"$PROJECT_ROOT/.venv/bin/python" -m pip install -r "$PROJECT_ROOT/backend/requirements.txt"

if ! grep -Fqx "$expected_cors" "$STAGING_ENV"; then
  die "$STAGING_ENV must allow localhost, 127.0.0.1, and $staging_ip."
fi
mapfile -t data_paths < <(
  resolve_data_paths "$STAGING_ENV" "$PROJECT_ROOT/.venv/bin/python" false
)
[[ "${#data_paths[@]}" -eq 3 ]] ||
  die "Could not resolve USERS_FILE, GROUPS_FILE, and MODELS_DIR from $STAGING_ENV."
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
    die "Staging data paths must be real directories, not symlinks: $data_path"
done
sudo test ! -L "$GROUPS_FILE" ||
  die "The staging groups file must not be a symlink: $GROUPS_FILE"
sudo install -d -o "$(id -un)" -g "$(id -gn)" -m 0750 \
  "$users_dir" "$groups_dir" "$MODELS_DIR"
sudo find "$MODELS_DIR" -type d \
  -exec chown "$(id -un):$(id -gn)" {} + \
  -exec chmod 0750 {} +
sudo find "$MODELS_DIR" -type f \
  -exec chown "$(id -un):$(id -gn)" {} + \
  -exec chmod 0640 {} +
sudo test ! -L "$USERS_FILE" ||
  die "The staging users file must not be a symlink: $USERS_FILE"
if sudo test -e "$USERS_FILE"; then
  sudo test -f "$USERS_FILE" ||
    die "Expected a regular staging users file: $USERS_FILE"
  sudo chown "$(id -un):$(id -gn)" "$USERS_FILE"
fi
if sudo test -e "$GROUPS_FILE"; then
  sudo test -f "$GROUPS_FILE" ||
    die "Expected a regular staging groups file: $GROUPS_FILE"
  sudo chown "$(id -un):$(id -gn)" "$GROUPS_FILE"
fi
ensure_admin_file "$USERS_FILE"
validate_users_file "$PROJECT_ROOT/.venv/bin/python" "$USERS_FILE"
ensure_groups_file "$GROUPS_FILE"
validate_groups_file "$PROJECT_ROOT/.venv/bin/python" "$GROUPS_FILE"

site_available=/etc/nginx/sites-available/formspace-staging
site_enabled=/etc/nginx/sites-enabled/formspace-staging
if sudo test -e "$site_available"; then
  if ! sudo cmp -s "$rendered_site" "$site_available"; then
    die "$site_available differs from the generated staging site; review it instead of overwriting."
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

service_user="$(id -un)"
service_group="$(id -gn)"
service_file=/etc/systemd/system/formspace-staging-api.service
cat > "$service_candidate" <<EOF
[Unit]
Description=Formspace 3D Viewer Staging API
After=network.target

[Service]
Type=simple
User=$service_user
Group=$service_group
WorkingDirectory=$PROJECT_ROOT/backend
Environment=APP_ENV_FILE=$STAGING_ENV
ExecStart=$PROJECT_ROOT/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8002 --workers 1 --proxy-headers --forwarded-allow-ips=127.0.0.1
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
sudo systemctl enable --now formspace-staging-api.service
sudo systemctl reload nginx

printf 'Staging setup complete for https://localhost, https://127.0.0.1, and https://%s.\n' \
  "$staging_ip"
printf 'Environment: %s (mode 0600)\n' "$STAGING_ENV"
printf 'Users file: %s\n' "$USERS_FILE"
printf 'Groups file: %s\n' "$GROUPS_FILE"
printf 'Models directory: %s\n' "$MODELS_DIR"
printf 'mkcert CA directory: %s\n' "$(mkcert -CAROOT)"
