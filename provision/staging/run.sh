#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/../common.sh"

command -v sudo >/dev/null 2>&1 || die "sudo is required to deploy staging files."
[[ -d "$PROJECT_ROOT/frontend/dist" ]] ||
  die "Build the frontend first with provision/staging/build.sh."
[[ -f "$PROJECT_ROOT/.env.staging" ]] ||
  die "Run provision/staging/setup.sh <staging-ipv4-address> first."

sudo install -d -o root -g root -m 0755 /var/www/formspace-staging
sudo cp -a "$PROJECT_ROOT/frontend/dist/." /var/www/formspace-staging/
sudo systemctl restart formspace-staging-api.service
sudo nginx -t
sudo systemctl reload nginx
sudo systemctl is-active --quiet formspace-staging-api.service ||
  die "The staging API service failed to start."

printf 'Staging app deployed. Open the configured HTTPS address in a browser.\n'
