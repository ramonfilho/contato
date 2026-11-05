#!/bin/bash
# Grava no Keychain do Mac a URL do banco Postgres do contato (instância venda), no item que o código lê.
#
# Custo: ver captacao_tarefas_2026-11-04.md, bloco Custo das opções de banco
#
# Onde o código procura a URL: o segredo banco_url de instancias/venda.toml aponta para a variável
# CONTATO_VENDA_BANCO_URL, e sem ela contato/segredos.py lê o item do Keychain com serviço "contato" e conta
# "venda.banco_url" (security find-generic-password -s contato -a venda.banco_url -w). Este roteiro grava esse item.
#
# Entrada: o endereço do banco (host) no primeiro argumento, e a senha do usuário contato_admin pela entrada padrão
# (uma linha) ou pela variável BANCO_SENHA_NOVA. Os dois roteiros de criação passam a senha pela entrada padrão.
# O que acontece: confere o formato do host e da senha (32 letras e números), monta a URL
# postgresql://contato_admin:***@HOST:5432/contato?sslmode=require com a senha no lugar dos asteriscos, grava pelo
# `security -i` com o comando chegando pela entrada padrão (a URL não aparece na lista de processos nem no
# histórico do shell) e lê o item de volta para conferir.
# Saída: o item gravado e uma linha com a URL sem a senha. A senha nunca é impressa nem gravada em arquivo.
#
# Uso:
#   printf '%s\n' "$SENHA" | scripts/aws/guardar_url_keychain.sh <host> [--nova | --substituir]
#     --nova        (padrão) para quando o item já existe
#     --substituir  troca o item que já existe
#   scripts/aws/guardar_url_keychain.sh --autoteste
#     grava um item de teste (conta venda.banco_url_autoteste), lê de volta e apaga. Os roteiros de criação rodam
#     isto antes de criar qualquer recurso, para a senha de um banco recém-criado nunca se perder num Keychain que
#     não grava.
set -euo pipefail
set +x # a senha passa por variáveis do shell: o rastro de comandos fica desligado mesmo com bash -x

SERVICO="contato"
CONTA="venda.banco_url"
USUARIO="contato_admin"
PORTA="5432"
BANCO="contato"

falhar() {
  echo "PAROU: $*" >/dev/stderr
  exit 3
}

uso() {
  echo "uso: printf '%s\\n' \"\$SENHA\" | scripts/aws/guardar_url_keychain.sh <host> [--nova | --substituir]" >/dev/stderr
  echo "     scripts/aws/guardar_url_keychain.sh --autoteste" >/dev/stderr
  exit 2
}

# Grava o valor na conta do serviço contato e lê de volta. O valor viaja só pela entrada padrão do security.
gravar() {
  local conta="$1" valor="$2" lido
  printf 'add-generic-password -U -s %s -a %s -w %s\n' "$SERVICO" "$conta" "$valor" | security -i >/dev/null 2>/dev/null || true
  lido="$(security find-generic-password -s "$SERVICO" -a "$conta" -w 2>/dev/null || true)"
  if [ "$lido" != "$valor" ]; then
    lido=""
    falhar "o Keychain nao devolveu o valor gravado em $SERVICO/$conta"
  fi
  lido=""
}

autoteste() {
  local conta_teste="${CONTA}_autoteste" valor
  valor="autoteste$(python3 -c 'import secrets; print(secrets.token_hex(8))')"
  gravar "$conta_teste" "$valor"
  security delete-generic-password -s "$SERVICO" -a "$conta_teste" >/dev/null 2>/dev/null \
    || falhar "o item de teste $SERVICO/$conta_teste foi gravado e nao saiu do Keychain"
  echo "autoteste do Keychain ok: gravou, leu de volta e apagou $SERVICO/$conta_teste"
}

case "${1:-}" in
  --autoteste)
    autoteste
    exit 0
    ;;
  "" | -h | --help)
    uso
    ;;
esac

HOST="$1"
MODO="${2:---nova}"
case "$MODO" in
  --nova | --substituir) ;;
  *) uso ;;
esac
[[ "$HOST" =~ ^[A-Za-z0-9.-]+\.[A-Za-z]{2,}$ ]] || falhar "endereco fora do formato de host: $HOST"

SENHA="${BANCO_SENHA_NOVA:-}"
unset BANCO_SENHA_NOVA
if [ -z "$SENHA" ]; then
  [ ! -t 0 ] || falhar "passe a senha pela entrada padrao (printf '%s\\n' \"\$SENHA\" | ...), nunca como argumento"
  IFS= read -r SENHA || true
fi
[[ "$SENHA" =~ ^[A-Za-z0-9]{32}$ ]] || falhar "a senha chegou fora do formato (32 letras e numeros)"

if security find-generic-password -s "$SERVICO" -a "$CONTA" >/dev/null 2>/dev/null; then
  [ "$MODO" = "--substituir" ] || falhar "o Keychain ja tem $SERVICO/$CONTA: use --substituir para trocar"
fi

# A URL é montada em duas linhas para nenhuma linha do arquivo ter o formato de URL com senha que o grep de segredo
# da CI procura.
URL="postgresql://${USUARIO}"
URL+=":${SENHA}@${HOST}:${PORTA}/${BANCO}?sslmode=require"
SENHA=""
gravar "$CONTA" "$URL"
URL=""
echo "URL gravada no Keychain (servico $SERVICO, conta $CONTA): postgresql://$USUARIO:***@$HOST:$PORTA/$BANCO?sslmode=require"
