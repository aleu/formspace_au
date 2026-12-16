#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/../common.sh"

command -v sudo >/dev/null 2>&1 || die "sudo is required to deploy production files."
[[ -d "$PROJECT_ROOT/frontend/dist" ]] ||
  die "Build the frontend first with provision/prod/build.sh."
[[ -f "$PROJECT_ROOT/.env.prod" ]] ||
  die "Run provision/prod/setup.sh <fully-qualified-domain> first."

sudo install -d -o root -g root -m 0755 /var/www/formspace
sudo cp -a "$PROJECT_ROOT/frontend/dist/." /var/www/formspace/
sudo systemctl restart formspace-api.service
sudo nginx -t
sudo systemctl reload nginx
sudo systemctl is-active --quiet formspace-api.service ||
  die "The production API service failed to start."

printf 'Production app deployed. Check the configured HTTPS site in a browser.\n'
