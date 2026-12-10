#!/usr/bin/env bash
# Laptop paper bot. Never pass live keys. Do not commit .env.
set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -d .venv ]]; then
  python3 -m venv .venv
  .venv/bin/python -m pip install -r requirements.txt
fi

if [[ ! -f .env ]]; then
  echo "Create a gitignored .env from .env.example with ALPACA_API_KEY, ALPACA_SECRET_KEY (or ALPACA_API_SECRET), and ALPACA_PAPER=true."
  exit 1
fi

exec .venv/bin/python -m options_bot "$@"
