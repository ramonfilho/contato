#!/bin/bash
# Peças comuns aos dois roteiros que criam o banco Postgres do contato na AWS (criar_banco_aurora.sh e
# criar_banco_lightsail.sh). Não roda sozinho: cada roteiro lê este arquivo com `source` logo no começo.
#
# Custo: ver captacao_tarefas_2026-11-04.md, bloco Custo das opções de banco
#
# O que mora aqui: os nomes do banco (iguais nas duas opções), a conferência da credencial do root e da região, a
# conferência do Keychain (com um autoteste de gravar e ler de volta antes de criar qualquer coisa paga), a geração
# da senha, a leitura do IP da casa, a migração pelo comando do próprio código (python -m contato.db migrar venda)
# e a prova do aceite (as 15 tabelas e as 4 visões da migração 0001, conferidas no banco novo).

# Os nomes do banco na AWS, iguais nas duas opções (escopo da tarefa 2, 05/11/2026).
INSTANCIA_CONTATO="venda"
NOME_AWS="contato-venda"
BANCO_INICIAL="contato"
USUARIO_MESTRE="contato_admin"
PORTA_BANCO="5432"
REGIAO="sa-east-1"

# O item do Keychain que o código lê: o segredo banco_url de instancias/venda.toml, que contato/segredos.py procura
# primeiro na variável CONTATO_VENDA_BANCO_URL e depois no serviço "contato", conta "venda.banco_url".
SERVICO_KEYCHAIN="contato"
CONTA_KEYCHAIN="venda.banco_url"

DIR_AWS="$(cd "$(dirname "${BASH_SOURCE[0]}")" || exit 1 ; pwd -P)"
RAIZ="$(cd "$DIR_AWS/../.." || exit 1 ; pwd -P)"
VENV="${CONTATO_VENV:-$HOME/.venvs/contato}"
PY="$VENV/bin/python"
export AWS_PAGER=""

RECURSO_CRIADO=0
URL_GUARDADA=0
CRIADOS=""

anotar_criado() {
  CRIADOS="${CRIADOS:+$CRIADOS, }$1"
}

falhar() {
  echo "PAROU: $*" >/dev/stderr
  exit 3
}

passo() {
  echo "[$(date '+%H:%M:%S')] $*"
}

mascarar_ip() {
  echo "${1%.*.*}.x.x"
}

conferir_ferramentas() {
  local programa
  for programa in aws python3 security curl; do
    command -v "$programa" >/dev/null || falhar "falta o programa $programa"
  done
  [ -x "$PY" ] || falhar "Python do contato nao encontrado em $PY (defina CONTATO_VENV)"
  if ! (cd "$RAIZ" || exit 1 ; "$PY" -c "import psycopg, contato.db" >/dev/null 2>/dev/null); then
    falhar "o Python $PY nao importa psycopg e contato.db a partir de $RAIZ (pip install -r requirements.txt)"
  fi
}

# O perfil default da CLI, com a credencial do root da conta, e a região sa-east-1. O Arn não é impresso.
conferir_root_e_regiao() {
  local arn regiao_perfil
  if [ "${AWS_PROFILE:-default}" != "default" ]; then
    falhar "AWS_PROFILE=${AWS_PROFILE} no ambiente, e o roteiro so roda com o perfil default"
  fi
  if [ -n "${AWS_ACCESS_KEY_ID:-}" ]; then
    falhar "AWS_ACCESS_KEY_ID no ambiente passaria por cima do perfil default: tire a variavel e rode de novo"
  fi
  arn="$(aws sts get-caller-identity --region "$REGIAO" --query Arn --output text)"
  case "$arn" in
    *:root) ;;
    *) falhar "a credencial do perfil default nao e a do root da conta" ;;
  esac
  arn=""
  regiao_perfil="$(aws configure get region || true)"
  if [ "$regiao_perfil" != "$REGIAO" ]; then
    falhar "o perfil default aponta para a regiao '$regiao_perfil', e o banco vai para $REGIAO"
  fi
  passo "AWS conferida: perfil default, credencial do root, regiao $REGIAO"
}

# Autoteste do Keychain (gravar, ler de volta e apagar um item de teste) e o item da URL livre.
# Com SUBSTITUIR_URL_KEYCHAIN=1, ou no modo --trocar-senha, o item que já existe é trocado.
conferir_keychain() {
  local pode_substituir="${1:-0}"
  "$DIR_AWS/guardar_url_keychain.sh" --autoteste
  if security find-generic-password -s "$SERVICO_KEYCHAIN" -a "$CONTA_KEYCHAIN" >/dev/null 2>/dev/null; then
    if [ "$pode_substituir" = "1" ]; then
      passo "o Keychain ja tem $SERVICO_KEYCHAIN/$CONTA_KEYCHAIN, e o item vai ser trocado"
    elif [ "${SUBSTITUIR_URL_KEYCHAIN:-0}" = "1" ]; then
      passo "o Keychain ja tem $SERVICO_KEYCHAIN/$CONTA_KEYCHAIN, e SUBSTITUIR_URL_KEYCHAIN=1 manda trocar"
    else
      falhar "o Keychain ja tem o item $SERVICO_KEYCHAIN/$CONTA_KEYCHAIN (outro banco?). Confira antes, e rode com SUBSTITUIR_URL_KEYCHAIN=1 para trocar"
    fi
  else
    passo "Keychain conferido: autoteste ok e $SERVICO_KEYCHAIN/$CONTA_KEYCHAIN livre"
  fi
}

flag_substituir() {
  if [ "${1:-0}" = "1" ] || [ "${SUBSTITUIR_URL_KEYCHAIN:-0}" = "1" ]; then
    echo "--substituir"
  else
    echo "--nova"
  fi
}

# A senha do contato_admin: 32 letras e números, do módulo secrets. Sai só pela saída do comando, que o roteiro
# guarda numa variável do shell, sem exportar.
gerar_senha() {
  python3 -c 'import secrets, string; a = string.ascii_letters + string.digits; print("".join(secrets.choice(a) for _ in range(32)))'
}

conferir_formato_senha() {
  [[ "$1" =~ ^[A-Za-z0-9]{32}$ ]] || falhar "a senha gerada saiu fora do formato (32 letras e numeros)"
}

ler_ip_casa() {
  local ip
  ip="$(curl -s --max-time 10 https://checkip.amazonaws.com | tr -d '[:space:]')"
  [[ "$ip" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] || falhar "nao deu para ler o IP publico da casa em checkip.amazonaws.com"
  echo "$ip"
}

# Abre o banco pelo código e repete enquanto ele não responde (o Aurora com 0 ACU leva uns 15 s para acordar, e o
# endereço novo leva alguns minutos para responder no DNS). Usa só o Keychain: a variável CONTATO_VENDA_BANCO_URL,
# se existir no ambiente, fica de fora para o comando não abrir outro banco.
rodar_com_tentativas() {
  local tentativa
  for tentativa in 1 2 3 4 5 6; do
    if (cd "$RAIZ" || exit 1 ; env -u CONTATO_VENDA_BANCO_URL "$PY" -m contato.db "$@"); then
      return 0
    fi
    if [ "$tentativa" -eq 6 ]; then
      falhar "o comando python -m contato.db $* nao passou em 6 tentativas"
    fi
    passo "o banco ainda nao respondeu, nova tentativa em 30 s ($tentativa de 6)"
    sleep 30
  done
}

# A migração pelo comando do próprio código e a prova do aceite, que imprime só nomes e contagens.
migrar_e_provar() {
  passo "migracao: python -m contato.db migrar $INSTANCIA_CONTATO"
  rodar_com_tentativas migrar "$INSTANCIA_CONTATO"
  passo "prova do aceite: as tabelas e as visoes da migracao 0001 no banco novo"
  (cd "$RAIZ" || exit 1 ; env -u CONTATO_VENDA_BANCO_URL "$PY" - <<'PY'
import re
import sys

from contato import config, db

sql = (db.PASTA_MIGRACOES / "0001_init.sql").read_text(encoding="utf-8")
tabelas_0001 = sorted(re.findall(r"^CREATE TABLE (\w+)", sql, re.M))
visoes_0001 = sorted(re.findall(r"^CREATE VIEW (\w+)", sql, re.M))

url = config.segredo(config.carregar("venda"), "banco_url")
con = db.conectar_leitura("venda", url)
url = None
try:
    no_banco_tabelas = set(db.tabelas(con))
    no_banco_visoes = set(db.visoes(con))
    versao = db.versao_atual(con)
finally:
    con.close()

faltam = [nome for nome in tabelas_0001 + visoes_0001 if nome not in no_banco_tabelas | no_banco_visoes]
print(f"tabelas da migracao 0001 no banco: {sum(t in no_banco_tabelas for t in tabelas_0001)} de {len(tabelas_0001)}")
for nome in tabelas_0001:
    print(f"  {'ok' if nome in no_banco_tabelas else 'FALTA'} {nome}")
print(f"visoes da migracao 0001 no banco: {sum(v in no_banco_visoes for v in visoes_0001)} de {len(visoes_0001)}")
for nome in visoes_0001:
    print(f"  {'ok' if nome in no_banco_visoes else 'FALTA'} {nome}")
print(f"tabelas no banco, contando schema_version e meta: {len(no_banco_tabelas)}")
print(f"versao do esquema: {versao}")
certo = not faltam and len(tabelas_0001) == 15 and len(visoes_0001) == 4
print("PROVA OK: 15 tabelas e 4 visoes da migracao 0001" if certo else f"PROVA FALHOU: faltam {len(faltam)}")
sys.exit(0 if certo else 1)
PY
  ) || falhar "a prova do aceite nao passou (linhas acima)"
}
