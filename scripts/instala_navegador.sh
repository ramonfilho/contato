#!/bin/bash
# Instala um motor do Playwright no GitHub com limite de tempo, em até 3 tentativas (ci.yml e telas.yml).
# Em 27/12/2026 o espelho de pacotes da Azure (azure.archive.ubuntu.com) ficou lento, e o pedaço 3/3 do Safari passou 19
# minutos baixando pacote antes de abrir o primeiro teste. As outras 151 instalações do dia levaram até 63 segundos.
# Da segunda tentativa em diante os pacotes vêm do espelho principal do Ubuntu. O que já baixou fica guardado e é aproveitado.
# Uso: bash scripts/instala_navegador.sh webkit|chromium
set -u
motor=${1:?diga o motor: webkit ou chromium} limite=${LIMITE_S:-100}
for vez in 1 2 3; do
  # os pacotes do sistema vão como root por fora do timeout, porque só assim ele derruba o apt-get que parou
  if sudo env "PATH=$PATH" "LD_LIBRARY_PATH=${LD_LIBRARY_PATH:-}" timeout -k 10 "$limite" python -m playwright install-deps "$motor" \
    && timeout -k 10 "$limite" python -m playwright install "$motor"; then exit 0; fi
  echo "a instalação do $motor parou ou falhou na tentativa $vez de 3"
  sudo dpkg --configure -a || true   # o apt-get cortado no meio deixa pacote por configurar
  sudo sed -i 's#//azure\.archive\.ubuntu\.com#//archive.ubuntu.com#' /etc/apt/apt-mirrors.txt /etc/apt/sources.list /etc/apt/sources.list.d/* || true
done
exit 1
