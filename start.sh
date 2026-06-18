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

echo "Starting frontend on 0.0.0.0:3000 ..."
cd "$ROOT/frontend"
nohup npm run dev -- --port 3000 --hostname 0.0.0.0 \
  > "$ROOT/logs/frontend.log" 2>&1 &
echo "  frontend pid: $!"

# Watchdog: restart frontend if it dies
cat > "$ROOT/logs/watchdog.sh" << 'WATCHDOG'
#!/usr/bin/env bash
ROOT="$1"
while true; do
  sleep 15
  if ! curl -s -o /dev/null --max-time 3 http://127.0.0.1:3000 2>/dev/null; then
    echo "$(date): frontend down, restarting..." >> "$ROOT/logs/watchdog.log"
    fuser -k 3000/tcp 2>/dev/null || true
    sleep 1
    cd "$ROOT/frontend"
    nohup npm run dev -- --port 3000 --hostname 0.0.0.0 \
      >> "$ROOT/logs/frontend.log" 2>&1 &
  fi
done
WATCHDOG
chmod +x "$ROOT/logs/watchdog.sh"
nohup bash "$ROOT/logs/watchdog.sh" "$ROOT" > /dev/null 2>&1 &
echo "  watchdog pid: $!"

sleep 4
echo ""
echo "App:      http://192.168.4.42:3000"
echo "API docs: http://192.168.4.42:8000/docs  (local only)"
echo ""
echo "Logs: fresh_start/logs/backend.log  |  worker.log  |  frontend.log"
