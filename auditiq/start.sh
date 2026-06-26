#!/usr/bin/env bash
# One-command launch: backend (FastAPI on :8001) + serves the pre-built
# frontend bundle from frontend/dist if present.
set -e

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

if [ ! -f "backend/.env" ]; then
  echo "backend/.env not found — copy .env.example to backend/.env and fill in your keys first."
  exit 1
fi

if ! python3 -c "import fastapi" 2>/dev/null; then
  echo "Installing backend dependencies..."
  pip install -r requirements.txt --break-system-packages
fi

if [ -d "frontend" ] && [ ! -d "frontend/dist" ] && command -v npm >/dev/null 2>&1; then
  echo "Building frontend..."
  (cd frontend && npm install && npm run build)
fi

echo "Starting Deloitte on port ${PORT:-8001}..."
cd backend
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8001}"
