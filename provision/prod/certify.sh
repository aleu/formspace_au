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

server_name="$1"
validate_server_name "$server_name"
require_commands getent sudo
require_resolvable_name "$server_name"

site_available=/etc/nginx/sites-available/formspace
sudo test -f "$site_available" ||
  die "Run provision/prod/setup.sh $server_name first."
sudo grep -Fq "server_name $server_name;" "$site_available" ||
  die "$site_available is not configured for $server_name."
sudo nginx -t

if [[ "$dry_run" == true ]]; then
  sudo certbot certonly --nginx --dry-run -d "$server_name"
  exit 0
fi

certbot_args=(--nginx --redirect --agree-tos -d "$server_name")
if [[ -n "${CERTBOT_EMAIL:-}" ]]; then
  certbot_args+=(--email "$CERTBOT_EMAIL")
fi
sudo certbot "${certbot_args[@]}"
sudo nginx -t
sudo systemctl reload nginx
sudo certbot renew --dry-run

printf 'Certificate installed for %s; renewal dry run passed.\n' "$server_name"
