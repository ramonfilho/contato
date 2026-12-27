#!/bin/bash
# Instala um motor do Playwright no GitHub com limite de tempo, em até 3 tentativas (ci.yml e telas.yml).
# Em 27/12/2026 uma instalação parou no meio e segurou o pedaço 3/3 do Safari por mais de 15 minutos, sem erro. As outras
# 151 do dia levaram 26 segundos no meio e 63 na mais demorada.
# Uso: bash scripts/instala_navegador.sh webkit|chromium
set -u
motor=${1:?diga o motor: webkit ou chromium} limite=${LIMITE_S:-100}
for vez in 1 2 3; do
  # os pacotes do sistema vão como root por fora do timeout, porque só assim ele derruba o apt-get que parou
  if sudo env "PATH=$PATH" "LD_LIBRARY_PATH=${LD_LIBRARY_PATH:-}" timeout -k 10 "$limite" python -m playwright install-deps "$motor" \
    && timeout -k 10 "$limite" python -m playwright install "$motor"; then exit 0; fi
  echo "a instalação do $motor parou ou falhou na tentativa $vez de 3"
  sudo dpkg --configure -a || true   # o apt-get cortado no meio deixa pacote por configurar
done
exit 1
