#!/usr/bin/env bash
# Atualiza a escala 5x2 (N1 e N2) direto no banco do servidor, a partir do arquivo backend/data/escala_5x2.json
# (gerado da planilha). NÃO mexe no Monitoramento 12x36.
#
# Uso (no servidor):
#   bash /opt/escala_app/deploy/atualizar-escala.sh                  # a partir de 14/12/2026
#   bash /opt/escala_app/deploy/atualizar-escala.sh 2026-12-14       # outra data de início
#   bash /opt/escala_app/deploy/atualizar-escala.sh 2026-12-14 --sim # só simula, sem perguntar nada
#   bash /opt/escala_app/deploy/atualizar-escala.sh 2026-12-14 --conferir # só compara planilha x sistema (lista as diferenças)
#
# O que faz, em ordem: 1) backup do banco  2) SIMULA e mostra o relatório  3) pergunta  4) aplica
set -euo pipefail

APP="${APP_DIR:-/opt/escala_app}"
A_PARTIR="${1:-2026-12-14}"
SO_SIMULAR="${2:-}"
BACK="$APP/backend"
cd "$BACK"

# --- ambiente python (venv) -------------------------------------------------
if   [ -f ".venv/bin/activate" ]; then source .venv/bin/activate
elif [ -f "venv/bin/activate"  ]; then source venv/bin/activate
elif [ -f "$APP/.venv/bin/activate" ]; then source "$APP/.venv/bin/activate"
else echo "ERRO: não achei o venv do backend (.venv ou venv)."; exit 1; fi

python -c "import openpyxl" 2>/dev/null || pip install -q openpyxl   # necessário para importar o .xlsx pela tela
[ -f data/escala_5x2.json ] || { echo "ERRO: backend/data/escala_5x2.json não existe (faça o git pull)."; exit 1; }

# --- 1) backup --------------------------------------------------------------
if [ "$SO_SIMULAR" != "--sim" ]; then
  mkdir -p "$APP/backups"
  ARQ="$APP/backups/escala_$(date +%Y%m%d_%H%M%S).dump"
  URL="$(grep -E '^DATABASE_URL=' .env | head -1 | cut -d= -f2- | tr -d '"'"'" | sed -E 's#^postgresql\+[a-z0-9]+://#postgresql://#; s#^postgres\+[a-z0-9]+://#postgresql://#')"
  if command -v pg_dump >/dev/null 2>&1 && [ -n "$URL" ]; then
    echo ">>> Backup do banco em $ARQ"
    pg_dump --format=custom --file="$ARQ" "$URL"
  else
    echo "AVISO: pg_dump não encontrado ou DATABASE_URL vazia — sem backup."
    read -r -p "Continuar mesmo assim? (digite sim): " R; [ "$R" = "sim" ] || exit 1
  fi
fi

if [ "$SO_SIMULAR" = "--conferir" ]; then
  python -m app.escala5x2.importar --a-partir "$A_PARTIR" --conferir
  exit 0
fi

# --- 2) simulação -----------------------------------------------------------
echo; echo ">>> SIMULAÇÃO (nada é gravado) a partir de $A_PARTIR"
python -m app.escala5x2.importar --a-partir "$A_PARTIR" --atualizar-cadastro
[ "$SO_SIMULAR" = "--sim" ] && exit 0

# --- 3) confirmação e 4) aplicação ------------------------------------------
echo
read -r -p "Conferiu o relatório? Aplicar no banco? (digite sim): " R
[ "$R" = "sim" ] || { echo "Cancelado. Nada foi gravado."; exit 0; }
python -m app.escala5x2.importar --a-partir "$A_PARTIR" --atualizar-cadastro --aplicar
echo; echo ">>> Conferência (planilha x sistema):"
python -m app.escala5x2.importar --a-partir "$A_PARTIR" --conferir
echo; echo ">>> Pronto. Abra o Cronograma (Ctrl+F5) para conferir."
echo ">>> Para desfazer: pg_restore --clean --dbname=\"\$URL\" $ARQ  (peça ajuda antes de restaurar)."
