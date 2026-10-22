#!/bin/bash
# deploy.sh <tag> [venda|partido ...]: instala a tag pedida e reinicia os timers (engenharia 3.12).
# Voltar uma versão é rodar o mesmo script com a tag anterior: scripts/deploy.sh v0.0.1
#
# Esqueleto de 22/10/2026. Os quatro primeiros passos funcionam (fetch, checkout, pip, migrações).
# O quinto, reiniciar os timers, só imprime o comando que vai rodar, até os rótulos do launchd
# (com.ramon.contato-<instancia>-*) e as units do systemd (contato-<instancia>.target) existirem.
set -euo pipefail

TAG="${1:-}"
if [ -z "$TAG" ]; then
  echo "uso: scripts/deploy.sh <tag> [venda|partido ...]" >&2
  exit 2
fi
shift
INSTANCIAS=("$@")
if [ ${#INSTANCIAS[@]} -eq 0 ]; then
  INSTANCIAS=(venda partido)
fi

RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
VENV="${CONTATO_VENV:-$HOME/.venvs/contato}"
PY="$VENV/bin/python"
if [ ! -x "$PY" ]; then
  echo "venv nao encontrado em $VENV (crie com: python3 -m venv $VENV)" >&2
  exit 1
fi

cd "$RAIZ"
echo "1/5 git fetch --tags origin"
git fetch --tags --quiet origin
echo "2/5 git checkout $TAG"
git checkout --quiet "$TAG"
echo "3/5 pip install (requirements.txt fixado e o pacote em modo editavel)"
"$PY" -m pip install --quiet -r requirements.txt
"$PY" -m pip install --quiet -e .
echo "4/5 migracoes"
for instancia in "${INSTANCIAS[@]}"; do
  "$PY" -m contato.db migrar "$instancia"
done
echo "5/5 reiniciar os timers (esqueleto: so imprime)"
case "$(uname -s)" in
  Darwin)
    for instancia in "${INSTANCIAS[@]}"; do
      echo "   launchctl kickstart -k gui/$(id -u)/com.ramon.contato-${instancia}-<job>  (a ligar quando os rotulos existirem)"
    done
    ;;
  Linux)
    for instancia in "${INSTANCIAS[@]}"; do
      echo "   systemctl restart contato-${instancia}.target  (a ligar quando as units existirem)"
    done
    ;;
esac
echo "instalada: $TAG ($(git rev-parse --short HEAD))"
