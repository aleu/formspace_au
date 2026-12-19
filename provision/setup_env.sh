#!/usr/bin/env bash
set -euo pipefail

# Install shared system prerequisites for development and production setup.
sudo apt-get update
sudo apt-get install -y curl ca-certificates

# Configure NodeSource for Node.js 22.
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -

sudo apt-get install -y \
  nodejs \
  python3 \
  python3-pip \
  python3-venv

node --version
npm --version
python3 --version
python3 -m pip --version

printf 'Installation completed successfully.\n'
