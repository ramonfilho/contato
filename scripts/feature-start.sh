#!/usr/bin/env bash
# Abre uma sala (worktree) nova para uma frente, SEMPRE a partir do origin/main atual.
#
# Porte do bring_data/scripts/feature-start.sh, trazido em 13/11/2026. Resolve o mesmo problema de lá: a sala que
# nasce de uma main local velha, quando outra sessão já avançou a main, e chega no fim com diff sujo e conflito.
# Cada frente tem a sua pasta, então o trabalho sem commit de uma não vaza para a outra.
#
# Uso:  bash scripts/feature-start.sh <ramo>        exemplo: bash scripts/feature-start.sh captura/amm
# A sala fica em ~/contato.worktrees/<ramo com a barra trocada por hífen>, fora do Desktop.
set -euo pipefail

ramo="${1:-}"
if [ -z "$ramo" ]; then
  echo "uso: bash scripts/feature-start.sh <ramo>" >&2
  exit 1
fi

aqui="$(cd "$(dirname "$0")/.." && pwd)"
comum="$(git -C "$aqui" rev-parse --path-format=absolute --git-common-dir)"
principal="$(dirname "$comum")"
salas="${CONTATO_SALAS:-$HOME/contato.worktrees}"
sala="$salas/${ramo//\//-}"

if [ -e "$sala" ]; then
  echo "Já existe uma sala em: $sala" >&2
  exit 1
fi

echo "-> git fetch origin (base atual)"
git -C "$principal" fetch origin --quiet

echo "-> sala nova a partir de origin/main"
mkdir -p "$salas"
git -C "$principal" worktree add --no-track "$sala" -b "$ramo" origin/main

# A trava local do push (.githooks/pre-push) vale para o clone inteiro, salas incluídas.
git -C "$principal" config core.hooksPath .githooks

echo ""
echo "Sala pronta: $sala"
echo "   ramo $ramo (base = origin/main atual)"
echo "   ao terminar: bash scripts/feature-finish.sh \"mensagem do commit\""
