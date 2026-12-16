#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3.11 or newer is required. Install Python and make sure 'python3' is on PATH." >&2
  exit 1
fi
if ! command -v npm >/dev/null 2>&1; then
  echo "Node.js 20 or newer (including npm) is required. Install Node.js and make sure 'npm' is on PATH." >&2
  exit 1
fi

if [ ! -f ".env" ] && [ -f ".env.example" ]; then
  cp .env.example .env
  echo "[NEUAURA] Created .env from .env.example"
fi
if [ ! -f ".env" ]; then
  echo "Missing .env.example. Restore it from the repository before starting." >&2
  exit 1
fi

if [ ! -x "backend/.venv/bin/python" ]; then
  echo "[NEUAURA] Creating Python virtual environment..."
  python3 -m venv backend/.venv
  echo "[NEUAURA] Installing backend dependencies..."
  backend/.venv/bin/python -m pip install -r backend/requirements.txt
fi

if [ ! -d "frontend/node_modules" ]; then
  echo "[NEUAURA] Installing frontend dependencies..."
  npm --prefix frontend ci
fi

echo "[NEUAURA] Initializing database and seed data..."
(cd backend && .venv/bin/python -m app.database.cli init)

echo "[NEUAURA] Starting backend (http://localhost:8000) and frontend (http://localhost:5173)..."
npm run dev
