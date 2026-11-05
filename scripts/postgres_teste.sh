#!/bin/bash
# Postgres local só para os testes (fase 1 do porte para Postgres, 05/11/2026).
#
# O desenho de 29/10 (sistemas_gatilho_nuvem_2026-10-29.md) previa "os testes do main com Postgres local
# (instalado pelo Homebrew, sem custo)". É isto: um servidor postgresql@16 do Homebrew numa porta alta
# (5499), ouvindo só em 127.0.0.1, com autenticação trust (sem senha: nada para vazar e nada para guardar),
# cluster em ~/sistemas/postgres_teste/pgdata/ (logs e socket na pasta de cima) e um banco chamado contato_teste. Os testes criam um esquema por teste
# dentro desse banco (tests/conftest.py) e apagam no fim. Nenhum dado real passa por aqui.
#
# Uso:
#   scripts/postgres_teste.sh iniciar     cria o cluster na primeira vez, sobe o servidor e imprime a URL
#   scripts/postgres_teste.sh parar       desliga
#   scripts/postgres_teste.sh estado      diz se está de pé
#
# A URL que os testes usam vem da variável CONTATO_TESTE_BANCO_URL, ou do padrão
# postgresql://127.0.0.1:5499/contato_teste quando ela não está definida.
set -euo pipefail

PORTA="${CONTATO_PG_TESTE_PORTA:-5499}"
DADOS="${CONTATO_PG_TESTE_DIR:-$HOME/sistemas/postgres_teste}"
BANCO="contato_teste"
CLUSTER="$DADOS/pgdata"
PREFIXO="$(brew --prefix postgresql@16 2>/dev/null || echo /opt/homebrew/opt/postgresql@16)"
BIN="$PREFIXO/bin"
if [ ! -x "$BIN/pg_ctl" ]; then
  echo "postgresql@16 nao instalado: brew install postgresql@16" >&2
  exit 2
fi

case "${1:-}" in
  iniciar)
    if [ ! -f "$CLUSTER/PG_VERSION" ]; then
      mkdir -p "$DADOS"
      LC_ALL=en_US.UTF-8 "$BIN/initdb" -D "$CLUSTER" --auth=trust --encoding=UTF8 --locale=en_US.UTF-8 -U "$USER" \
        > "$DADOS/initdb.log" 2>&1
    fi
    if ! "$BIN/pg_ctl" -D "$CLUSTER" status > /dev/null 2>&1; then
      "$BIN/pg_ctl" -D "$CLUSTER" -o "-p $PORTA -c listen_addresses=127.0.0.1 -k $DADOS" -l "$DADOS/servidor.log" -w start
    fi
    if ! "$BIN/psql" -h 127.0.0.1 -p "$PORTA" -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = '$BANCO'" | grep -q 1; then
      "$BIN/createdb" -h 127.0.0.1 -p "$PORTA" "$BANCO"
    fi
    echo "postgresql://127.0.0.1:$PORTA/$BANCO"
    ;;
  parar)
    "$BIN/pg_ctl" -D "$CLUSTER" -m fast stop
    ;;
  estado)
    "$BIN/pg_ctl" -D "$CLUSTER" status
    ;;
  *)
    echo "uso: scripts/postgres_teste.sh iniciar|parar|estado" >&2
    exit 2
    ;;
esac
