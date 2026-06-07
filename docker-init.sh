#!/usr/bin/env bash
# Generates a .env file with fresh security keys, then starts the stack.
# Run once on a new host: ./docker-init.sh
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

if [ -f "$SCRIPT_DIR/.env" ]; then
  echo ".env already exists — skipping key generation."
  echo "Delete .env to regenerate keys (this will invalidate existing sessions and encrypted data)."
else
  echo "Generating .env with fresh security keys..."
  PYTHON=$(command -v python3 || command -v python)
  JWT_KEY=$($PYTHON -c "import secrets; print(secrets.token_hex(32))")
  FERNET_KEY=$($PYTHON -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
  PG_PASS=$($PYTHON -c "import secrets; print(secrets.token_urlsafe(24))")
  sed \
    -e "s|replace_with_64_hex_chars|$JWT_KEY|" \
    -e "s|replace_with_fernet_key|$FERNET_KEY|" \
    -e "s|POSTGRES_PASSWORD=changeme|POSTGRES_PASSWORD=$PG_PASS|" \
    "$SCRIPT_DIR/.env.example" > "$SCRIPT_DIR/.env"
  echo ".env created."
fi

cd "$SCRIPT_DIR"
docker compose up --build -d
echo ""
echo "Stack is starting. Access at http://$(hostname -I | awk '{print $1}'):3000"
echo "API docs:            http://localhost:8000/docs"
echo "To follow logs:      docker compose logs -f"
