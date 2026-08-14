#!/usr/bin/env bash
# DataVision — sobe o backend local (cria o venv na primeira vez).
set -euo pipefail
cd "$(dirname "$0")/../backend"

if [ ! -d .venv ]; then
  echo "→ criando venv e instalando dependências…"
  python3 -m venv .venv
  .venv/bin/pip install -q --upgrade pip
  .venv/bin/pip install -q -r requirements.txt
fi

# Dev: liga o modo de desenvolvimento (mídia file://), semeia o tenant demo e
# define um segredo de auth (em produção use os defaults seguros — ver docs/DEPLOY.md).
export DV_DEV_MODE="${DV_DEV_MODE:-true}"
export DV_SEED_DEMO="${DV_SEED_DEMO:-true}"
export DV_AUTH_SECRET="${DV_AUTH_SECRET:-dev-inseguro-troque-em-producao}"

exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8300 ${1+"$@"}
