#!/bin/bash
# Rodadas do sistema de contato pelo launchd. Uso: rodada.sh <job> <venda|partido>
#   job        o módulo contato/jobs/<job>.py, rodado como: python -m contato.jobs.<job> --instancia <instancia>
#   instancia  venda ou partido. Cada uma tem a própria pasta em ~/sistemas/<instancia>/ (banco, logs, PAUSADO).
# Copiado de empregabilidade/sistema/rodada.sh em 22/10/2026 (engenharia, seção 3.2): trava por pasta
# (mkdir é atômico), limite de tempo e log em arquivo. O Mac não tem o binário timeout, e o limite é o
# Python do sistema esperando o processo, o mesmo truque do molde. O rótulo do launchd de cada rodada é
# com.bringdata.<instancia>-<nome> (plists versionados em launchd/).
# O launchd não chama este script pelo /bin/bash: o macOS nega a Mesa (e a pasta do clone fica nela) ao
# bash chamado direto, com "Operation not permitted" e código 126 (visto às 16:27 de 22/10). Os plists
# chamam o lançador ~/Library/Application Support/linkedin-diario/linkedin-diario, o mesmo do
# empregabilidade (permissão da Mesa aprovada por ele em 23/09), que passa SÓ o caminho do script ao bash.
# Por isso o job e a instância também vêm pelas variáveis CONTATO_JOB e CONTATO_INSTANCIA, quando os
# argumentos faltam (os argumentos ganham, para rodar à mão).
# Variáveis que o plist pode passar, nenhuma delas segredo:
#   CONTATO_JOB       o job, quando não vem como primeiro argumento (ex.: vazio)
#   CONTATO_INSTANCIA a instância, quando não vem como segundo argumento (venda ou partido)
#   CONTATO_REPO      a pasta do clone (padrão: a pasta acima desta)
#   CONTATO_VENV      o venv com o pacote instalado (padrão: ~/.venvs/contato)
#   CONTATO_LIMITE_S  o limite de tempo da rodada em segundos (padrão: 600)
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
unset CLAUDECODE CLAUDE_CODE_ENTRYPOINT
JOB="${1:-${CONTATO_JOB:-}}"
INSTANCIA="${2:-${CONTATO_INSTANCIA:-}}"
if [ -z "$JOB" ] || [ -z "$INSTANCIA" ]; then
  echo "uso: rodada.sh <job> <venda|partido>  (ou as variaveis CONTATO_JOB e CONTATO_INSTANCIA)" >&2
  exit 2
fi
# O nome do job entra em caminho de arquivo e em nome de módulo: só letra minúscula, número e sublinhado.
case "$JOB" in
  *[![:lower:][:digit:]_]*) echo "$(date '+%F %T') nome de job invalido: $JOB" >&2; exit 2 ;;
esac
case "$INSTANCIA" in
  venda|partido) ;;
  *) echo "$(date '+%F %T') instancia desconhecida: $INSTANCIA" >&2; exit 2 ;;
esac
REPO="${CONTATO_REPO:-$(cd "$(dirname "$0")/.." && pwd)}"
VENV="${CONTATO_VENV:-$HOME/.venvs/contato}"
PY="$VENV/bin/python"
if [ ! -x "$PY" ]; then
  echo "$(date '+%F %T') venv nao encontrado em $VENV" >&2
  exit 1
fi
PASTA="$HOME/sistemas/$INSTANCIA"
LOGDIR="$PASTA/logs"
mkdir -p "$LOGDIR"
LOG="$LOGDIR/rodada_${JOB}_$(date +%F).log"
TRAVA="$LOGDIR/.rodada_${JOB}.lock"
LIMITE="${CONTATO_LIMITE_S:-600}"
cd "$REPO" || exit 1
# Trava com mais de 120 minutos é de uma rodada que morreu sem limpar, e sai do caminho.
if [ -d "$TRAVA" ] && [ -n "$(find "$TRAVA" -maxdepth 0 -mmin +120)" ]; then rmdir "$TRAVA" 2>/dev/null; fi
if ! mkdir "$TRAVA" 2>/dev/null; then
  echo "$(date '+%F %T') outra rodada $JOB da $INSTANCIA em andamento, esta nao roda" >> "$LOG"
  exit 0
fi
trap 'rmdir "$TRAVA" 2>/dev/null' EXIT
CMD=("$PY" -m "contato.jobs.$JOB" --instancia "$INSTANCIA")
echo "=== $(date '+%F %T') inicio: ${CMD[*]} (limite ${LIMITE}s) ===" >> "$LOG"
/usr/bin/python3 - "$LIMITE" "$LOG" "${CMD[@]}" <<'PY'
import os, signal, subprocess, sys
limite, log, cmd = int(sys.argv[1]), sys.argv[2], sys.argv[3:]
with open(log, "a") as saida:
    proc = subprocess.Popen(cmd, stdout=saida, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
    try:
        codigo = proc.wait(timeout=limite)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
        saida.write("\n[rodada parada pelo limite de %d segundos]\n" % limite)
        codigo = 124
sys.exit(codigo)
PY
CODIGO=$?
echo "=== $(date '+%F %T') fim, codigo $CODIGO ===" >> "$LOG"
exit $CODIGO
