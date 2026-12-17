#!/usr/bin/env bash
set -euo pipefail

PROVISION_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "$PROVISION_DIR/.." && pwd)"

node_install_help() {
  cat >&2 <<'EOF'
Install Node.js 20+ and npm before building. Prefer a currently supported LTS
release; the official Ubuntu instructions are at:
https://nodejs.org/en/download/package-manager

The Node.js installation includes npm. Verify with:
  node --version
  npm --version

Vite is already pinned as a project dependency. `npm ci` below installs the
local Vite version; do not install Vite globally.
EOF
}

if ! command -v node >/dev/null 2>&1; then
  printf 'Error: Node.js is not installed.\n' >&2
  node_install_help
  exit 1
fi

node_major="$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null)" || {
  printf 'Error: Could not determine the installed Node.js version.\n' >&2
  node_install_help
  exit 1
}
if [[ ! "$node_major" =~ ^[0-9]+$ ]] || (( node_major < 20 )); then
  printf 'Error: Node.js 20 or newer is required (found %s).\n' "$node_major" >&2
  node_install_help
  exit 1
fi

if ! command -v npm >/dev/null 2>&1; then
  printf 'Error: npm is not available.\n' >&2
  node_install_help
  exit 1
fi

cd "$PROJECT_ROOT"
printf 'Installing frontend dependencies, including the project-local Vite, with npm ci.\n'
npm ci
env VITE_API_BASE= npm run build
