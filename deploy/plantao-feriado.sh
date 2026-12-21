#!/usr/bin/env bash
# Marca P (plantão) nos feriados 25/12 e 01/01 e FC (folga compensatória) na folga informada, SEM mudar a escala de ninguém.
# Lista em backend/data/plantao_feriado_2026.json. Uso (no servidor):  cd /opt/escala_app && bash deploy/plantao-feriado.sh
set -euo pipefail
APP="${APP_DIR:-/opt/escala_app}"; cd "$APP/backend"
if   [ -f ".venv/bin/activate" ]; then source .venv/bin/activate
elif [ -f "venv/bin/activate"  ]; then source venv/bin/activate
else echo "ERRO: não achei o venv do backend."; exit 1; fi
echo ">>> SIMULAÇÃO (nada é gravado)"; python -m app.escala5x2.plantao_feriado
read -r -p "Conferiu? Aplicar no banco? (digite sim): " R; [ "$R" = "sim" ] || { echo "Cancelado. Nada foi gravado."; exit 0; }
mkdir -p "$APP/backups"; ARQ="$APP/backups/escala_$(date +%Y%m%d_%H%M%S).dump"
URL="$(grep -E '^DATABASE_URL=' .env | head -1 | cut -d= -f2- | tr -d '"'"'" | sed -E 's#^postgresql\+[a-z0-9]+://#postgresql://#')"
if command -v pg_dump >/dev/null 2>&1 && [ -n "$URL" ]; then pg_dump --format=custom --file="$ARQ" "$URL" && echo ">>> Backup: $ARQ"; else echo "AVISO: sem pg_dump — sem backup."; fi
python -m app.escala5x2.plantao_feriado --aplicar
echo ">>> Pronto. Abra o Cronograma (Ctrl+F5)."
