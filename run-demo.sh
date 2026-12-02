#!/usr/bin/env bash
# Try snAPIcat on your own computer without an OCLC key or sign-in.
# Every OCLC record is made up. Open http://127.0.0.1:8080/ when it starts, and press Ctrl+C to stop.
# Needs Python 3.12 and Node.js 20 or later.
set -euo pipefail
cd "$(dirname "$0")"

echo "Building the client pages..."
if [ ! -d apps/client/node_modules ]; then
  (cd apps/client && npx --yes yarn@1.22.22 install --frozen-lockfile --ignore-scripts)
fi
(cd apps/client && npm run --silent build)

echo "Setting up the server..."
if [ ! -x apps/server/venv/bin/python ]; then
  python3.12 -m venv apps/server/venv
fi
apps/server/venv/bin/pip install --quiet -r apps/server/requirements.txt

cd apps/server
# Settings here override apps/server/.env. Sign-in is off, so the app only accepts
# connections from this computer.
export DEMO_MODE=true DEV_USER=demo AUTH_PROXY_SECRET= HOST=127.0.0.1 PORT="${PORT:-8080}" AUTO_RELOAD=false
exec venv/bin/python app.py
