#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ ! -x .venv/bin/python ]]; then
  echo "Run ./install.sh first."
  exit 1
fi
if ! .venv/bin/python -c "import cryptography" >/dev/null 2>&1; then
  echo "Missing TLS dependency detected. Repairing WiCam dependencies..."
  .venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt
fi
exec .venv/bin/python pc_client.py
