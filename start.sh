#!/usr/bin/env bash
set -e
ROOT="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$ROOT/logs"

# Kill anything on the ports first
fuser -k 8000/tcp 2>/dev/null || true
fuser -k 3000/tcp 2>/dev/null || true
pkill -f "watchdog.sh" 2>/dev/null || true
sleep 1

echo "Starting backend on 0.0.0.0:8000 ..."
cd "$ROOT/backend"
nohup "$ROOT/.venv/bin/uvicorn" main:app --host 0.0.0.0 --port 8000 \
  > "$ROOT/logs/backend.log" 2>&1 &
echo "  backend pid: $!"

echo "Starting background worker ..."
nohup "$ROOT/.venv/bin/python" "$ROOT/backend/worker.py" \
  > "$ROOT/logs/worker.log" 2>&1 &
echo "  worker  pid: $!"

echo "Building frontend ..."
cd "$ROOT/frontend"
npm run build > "$ROOT/logs/frontend_build.log" 2>&1 && echo "  build ok" || { echo "  build FAILED — see logs/frontend_build.log"; exit 1; }

# Standalone server needs public/ and .next/static/ copied alongside it
cp -r "$ROOT/frontend/public" "$ROOT/frontend/.next/standalone/public"
cp -r "$ROOT/frontend/.next/static" "$ROOT/frontend/.next/standalone/.next/static"

echo "Starting frontend on 0.0.0.0:3000 ..."
# Use standalone server — much lower memory footprint than `next start`
PORT=3001 HOSTNAME=0.0.0.0 nohup node "$ROOT/frontend/.next/standalone/server.js" \
  > "$ROOT/logs/frontend.log" 2>&1 &
echo "  frontend pid: $!"

sleep 4
echo ""
echo "App:      http://192.168.4.42:3001"
echo "API docs: http://192.168.4.42:8000/docs  (local only)"
echo ""
echo "Logs: fresh_start/logs/backend.log  |  worker.log  |  frontend.log"
