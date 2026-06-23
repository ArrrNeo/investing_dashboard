#!/usr/bin/env bash
# setup.sh — install dependencies, build frontend, install systemd services, start app.
# Run once after git clone, or re-run after a git pull to rebuild and restart.
#
# Usage:
#   ./setup.sh          # full install + start
#   ./setup.sh --restart-only   # skip install/build, just restart services

set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$REPO_DIR/backend"
FRONTEND_DIR="$REPO_DIR/frontend"
VENV_DIR="$REPO_DIR/.venv"
SERVICE_DIR="$HOME/.config/systemd/user"

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; NC='\033[0m'
info()  { echo -e "${GREEN}▶${NC} $*"; }
warn()  { echo -e "${YELLOW}⚠${NC}  $*"; }
error() { echo -e "${RED}✗${NC} $*" >&2; exit 1; }

RESTART_ONLY=false
for arg in "$@"; do [[ "$arg" == "--restart-only" ]] && RESTART_ONLY=true; done

# ── Preflight ─────────────────────────────────────────────────────────────────

info "Checking prerequisites…"

command -v python3 >/dev/null || error "python3 not found. Install python3.11+ first."
command -v node    >/dev/null || error "node not found. Install Node.js 18+ (nvm recommended)."
command -v npm     >/dev/null || error "npm not found."
command -v git     >/dev/null || error "git not found."

PYTHON_MINOR=$(python3 -c "import sys; print(sys.version_info.minor)")
if [[ $(python3 -c "import sys; print(sys.version_info.major)") -lt 3 || $PYTHON_MINOR -lt 11 ]]; then
  warn "Python 3.11+ recommended (found $(python3 --version)). Continuing anyway."
fi

NODE_MAJOR=$(node -e "process.stdout.write(process.versions.node.split('.')[0])")
if [[ $NODE_MAJOR -lt 18 ]]; then
  error "Node.js 18+ required (found $(node --version))."
fi

# ── Secrets check ─────────────────────────────────────────────────────────────

if [[ ! -f "$REPO_DIR/secrets.json" ]]; then
  warn "secrets.json not found. Copying from secrets.json.example…"
  if [[ -f "$REPO_DIR/secrets.json.example" ]]; then
    cp "$REPO_DIR/secrets.json.example" "$REPO_DIR/secrets.json"
    warn "Edit secrets.json with your API keys before starting the app."
  else
    error "secrets.json missing and no secrets.json.example found. Create secrets.json before continuing."
  fi
fi

if $RESTART_ONLY; then
  info "Skipping install/build (--restart-only mode)"
else

# ── Backend ───────────────────────────────────────────────────────────────────

info "Setting up Python virtual environment…"
python3 -m venv "$VENV_DIR"
"$VENV_DIR/bin/pip" install --quiet --upgrade pip
"$VENV_DIR/bin/pip" install --quiet -r "$BACKEND_DIR/requirements.txt"
info "Backend dependencies installed."

# Run alembic migrations if alembic.ini exists
if [[ -f "$BACKEND_DIR/alembic.ini" ]]; then
  info "Running database migrations…"
  cd "$BACKEND_DIR"
  "$VENV_DIR/bin/alembic" upgrade head
  cd "$REPO_DIR"
fi

# Generate backend secrets if missing
if [[ ! -f "$BACKEND_DIR/.fernet.key" ]]; then
  info "Generating Fernet encryption key…"
  "$VENV_DIR/bin/python3" -c "
from cryptography.fernet import Fernet
import pathlib
pathlib.Path('$BACKEND_DIR/.fernet.key').write_text(Fernet.generate_key().decode())
"
fi
if [[ ! -f "$BACKEND_DIR/.jwt_secret" ]]; then
  info "Generating JWT secret…"
  python3 -c "import secrets; print(secrets.token_hex(32))" > "$BACKEND_DIR/.jwt_secret"
fi
if [[ ! -f "$BACKEND_DIR/.admin_creds" ]]; then
  ADMIN_PASS=$(python3 -c "import secrets; print(secrets.token_urlsafe(16))")
  echo "$ADMIN_PASS" > "$BACKEND_DIR/.admin_creds"
  info "Generated admin password: $ADMIN_PASS  (saved to backend/.admin_creds)"
fi

# ── Frontend ──────────────────────────────────────────────────────────────────

info "Installing frontend dependencies…"
cd "$FRONTEND_DIR"
npm install --silent

info "Building Next.js frontend…"
npm run build

info "Copying static assets to standalone output…"
cp -r "$FRONTEND_DIR/public"       "$FRONTEND_DIR/.next/standalone/public"
cp -r "$FRONTEND_DIR/.next/static" "$FRONTEND_DIR/.next/standalone/.next/static"

cd "$REPO_DIR"

fi  # end of --restart-only skip block

# ── Systemd services ──────────────────────────────────────────────────────────

NODE_BIN=$(command -v node)
UVICORN_BIN="$VENV_DIR/bin/uvicorn"
NODE_PATH=$(dirname "$NODE_BIN")

info "Installing systemd user services…"
mkdir -p "$SERVICE_DIR"

cat > "$SERVICE_DIR/portfolio-backend.service" <<EOF
[Unit]
Description=Portfolio Tracker — FastAPI backend
After=network-online.target
Wants=network-online.target
StartLimitIntervalSec=0

[Service]
Type=simple
WorkingDirectory=$BACKEND_DIR
ExecStart=$UVICORN_BIN main:app --host 0.0.0.0 --port 8000
Environment="PATH=$VENV_DIR/bin:$NODE_PATH:/home/$USER/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
Environment="VIRTUAL_ENV=$VENV_DIR"
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=default.target
EOF

cat > "$SERVICE_DIR/portfolio-worker.service" <<EOF
[Unit]
Description=Portfolio Tracker — background worker (positions, market data, fundamentals)
After=network-online.target portfolio-backend.service
Wants=network-online.target
StartLimitIntervalSec=0

[Service]
Type=simple
WorkingDirectory=$BACKEND_DIR
ExecStart=$VENV_DIR/bin/python worker.py
Environment="PATH=$VENV_DIR/bin:$NODE_PATH:/home/$USER/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
Environment="VIRTUAL_ENV=$VENV_DIR"
Restart=always
RestartSec=10
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=default.target
EOF

cat > "$SERVICE_DIR/portfolio-frontend.service" <<EOF
[Unit]
Description=Portfolio Tracker — Next.js frontend
After=network-online.target portfolio-backend.service
Wants=network-online.target
StartLimitIntervalSec=0

[Service]
Type=simple
WorkingDirectory=$FRONTEND_DIR/.next/standalone
ExecStart=$NODE_BIN server.js
Environment="PORT=3001"
Environment="PATH=$NODE_PATH:/home/$USER/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable portfolio-backend.service portfolio-worker.service portfolio-frontend.service

# Enable linger so services start at boot (not just on login)
if command -v loginctl >/dev/null; then
  loginctl enable-linger "$USER" 2>/dev/null || warn "Could not enable linger — services will only start on login, not at boot."
fi

# ── Start / restart ───────────────────────────────────────────────────────────

info "Starting services…"
systemctl --user restart portfolio-backend.service
systemctl --user restart portfolio-worker.service
systemctl --user restart portfolio-frontend.service

sleep 3

BACKEND_STATUS=$(systemctl --user is-active portfolio-backend.service)
WORKER_STATUS=$(systemctl --user is-active portfolio-worker.service)
FRONTEND_STATUS=$(systemctl --user is-active portfolio-frontend.service)

echo ""
echo "┌─────────────────────────────────────────────────┐"
echo "│           Portfolio Tracker — Status             │"
echo "├──────────────────────────┬──────────────────────┤"
printf "│ %-24s │ %-20s │\n" "portfolio-backend"  "$BACKEND_STATUS"
printf "│ %-24s │ %-20s │\n" "portfolio-worker"   "$WORKER_STATUS"
printf "│ %-24s │ %-20s │\n" "portfolio-frontend" "$FRONTEND_STATUS"
echo "└──────────────────────────┴──────────────────────┘"
echo ""

if [[ "$BACKEND_STATUS" == "active" && "$WORKER_STATUS" == "active" && "$FRONTEND_STATUS" == "active" ]]; then
  info "App is running:"
  echo "   Frontend → http://localhost:3001"
  echo "   Backend  → http://localhost:8000/docs"
  echo ""
  echo "Useful commands:"
  echo "   journalctl --user -u portfolio-backend  -f   # backend logs"
  echo "   journalctl --user -u portfolio-worker   -f   # worker logs (positions/market data)"
  echo "   journalctl --user -u portfolio-frontend -f   # frontend logs"
  echo "   ./setup.sh --restart-only                    # rebuild after git pull"
else
  warn "One or more services failed to start. Check logs:"
  [[ "$BACKEND_STATUS"  != "active" ]] && echo "   journalctl --user -u portfolio-backend  -xe"
  [[ "$WORKER_STATUS"   != "active" ]] && echo "   journalctl --user -u portfolio-worker   -xe"
  [[ "$FRONTEND_STATUS" != "active" ]] && echo "   journalctl --user -u portfolio-frontend -xe"
  exit 1
fi
