#!/usr/bin/env bash
set -euo pipefail

PROVISION_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "$PROVISION_DIR/.." && pwd)"

command -v npm >/dev/null 2>&1 || {
  printf 'Error: Node.js/npm is required to build the frontend.\n' >&2
  exit 1
}

cd "$PROJECT_ROOT"
npm ci
env VITE_API_BASE= npm run build
