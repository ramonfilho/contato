#!/bin/bash
# Cria o banco Postgres do contato (instância venda) na AWS como banco gerenciado do Lightsail, plano micro, em São
# Paulo (sa-east-1, que tem o serviço nas zonas a, b e c, conferido em 05/11/2026 com get-regions). É uma das duas
# opções que o Ramon escolheu. A outra é criar_banco_aurora.sh, e o RDS padrão na Virgínia só entra se nenhuma das
# duas atender.
#
# Custo: ver captacao_tarefas_2026-11-04.md, bloco Custo das opções de banco
#
# Decisão dele, 05/11/2026 por volta das 15:15: "Eu fico com o serverless ou com o Light Sale. ou o Postgrease
# padrão que a gente estava usando na Virginia, só se nenhuma dessas duas opções atenderem."
#
# A abertura mínima que o Lightsail permite: o banco gerenciado do Lightsail não tem lista de IPs. O modo público é
# ligado ou desligado, e ligado aceita conexão de qualquer endereço, com usuário e senha. O roteiro liga o modo
# público só porque o Mac precisa conectar (os jobs ainda rodam nele), exige TLS no servidor (rds.force_ssl = 1) e
# no cliente (sslmode=require na URL), e a senha tem 32 letras e números. Quando os jobs forem para a nuvem
# (tarefa 9), numa instância do Lightsail na mesma região, o modo público pode ser desligado com
# aws lightsail update-relational-database --relational-database-name contato-venda --no-publicly-accessible --apply-immediately
# O Lightsail também não tem proteção contra exclusão. O backup automático vem ligado, com 7 dias, e o disco do
# plano micro já é criptografado (get-relational-database-bundles, isEncrypted).
#
# Entrada: a credencial do root no perfil default da CLI da AWS (região sa-east-1) e o Python do contato com o
# psycopg (~/.venvs/contato, ou CONTATO_VENV).
# O que acontece com --pode-criar, em ordem:
#   1- confere a credencial do root, a região, o Keychain (autoteste), o nome livre, a versão e o plano.
#   2- gera a senha do contato_admin (32 letras e números, módulo secrets do Python), que só existe na memória.
#   3- cria o banco contato-venda: PostgreSQL 16 (postgres_16, 16.15), plano micro (micro_2_0), banco inicial contato,
#      usuário mestre contato_admin, modo público ligado. A senha entra pela entrada padrão do comando da AWS
#      (file:///dev/stdin), e assim não aparece na lista de processos.
#   4- espera o estado available (get-relational-database a cada 30 s, até 60 min).
#   5- grava a URL no Keychain (guardar_url_keychain.sh, senha pela entrada padrão).
#   6- liga o rds.force_ssl e espera o banco voltar a available.
#   7- aplica a migração pelo comando do código (python -m contato.db migrar venda) e confere a prova do aceite.
# Saída: o banco no ar, a URL no Keychain (serviço contato, conta venda.banco_url) e a prova, que imprime só nomes e
# contagens. A senha nunca é impressa nem gravada em arquivo.
#
# Uso:
#   scripts/aws/criar_banco_lightsail.sh                 só confere e mostra o plano, sem criar nada na AWS
#   scripts/aws/criar_banco_lightsail.sh --pode-criar    cria, depois do "pode criar" do Ramon
#   scripts/aws/criar_banco_lightsail.sh --migrar        só a migração e a prova, num banco que já existe
#   scripts/aws/criar_banco_lightsail.sh --trocar-senha  gera senha nova para o banco que já existe e regrava o
#                                                        Keychain (o conserto quando a criação parou antes da URL)
# O Keychain já com o item venda.banco_url faz o --pode-criar parar, a não ser com SUBSTITUIR_URL_KEYCHAIN=1.
set -euo pipefail
set +x # a senha passa por variáveis do shell: o rastro de comandos fica desligado mesmo com bash -x

# shellcheck source=scripts/aws/_comum.sh
source "$(dirname "${BASH_SOURCE[0]}")/_comum.sh"

# PostgreSQL 16 para ficar na mesma versão do Aurora e do Postgres de teste (postgresql@16 do Homebrew e postgres:16
# da CI). Em 05/11/2026 sa-east-1 oferecia postgres_13 a postgres_18, e o postgres_16 era a 16.15.
BLUEPRINT="postgres_16"
# O plano micro: 1 GB de memória, 2 vCPU e 40 GB de disco criptografado (get-relational-database-bundles, 05/11/2026).
BUNDLE="micro_2_0"
NOME_LS="$NOME_AWS"
ESPERA_MAX_S=3600
TAGS_LS=(key=projeto,value=contato key=instancia,value=venda)

MODO="conferir"
case "${1:-}" in
  "") ;;
  --pode-criar) MODO="criar" ;;
  --migrar) MODO="migrar" ;;
  --trocar-senha) MODO="trocar" ;;
  *)
    echo "uso: scripts/aws/criar_banco_lightsail.sh [--pode-criar | --migrar | --trocar-senha]" >/dev/stderr
    exit 2
    ;;
esac

ao_sair() {
  local codigo=$?
  if [ "$codigo" -ne 0 ]; then
    if [ "$RECURSO_CRIADO" = "1" ]; then
      if [ "$URL_GUARDADA" = "0" ]; then
        echo "ATENCAO: o banco $NOME_LS foi criado e a URL nao chegou ao Keychain. A senha gerada morreu com este processo." >/dev/stderr
        echo "Conserto: scripts/aws/criar_banco_lightsail.sh --trocar-senha (senha nova no banco e no Keychain)." >/dev/stderr
      else
        echo "O banco $NOME_LS existe e a URL esta no Keychain. Para seguir de onde parou:" >/dev/stderr
        echo "  scripts/aws/criar_banco_lightsail.sh --migrar" >/dev/stderr
      fi
    fi
  fi
}
trap ao_sair EXIT

banco_existe() {
  aws lightsail get-relational-databases --region "$REGIAO" \
    --query "relationalDatabases[?name=='$NOME_LS'].name" --output text
}

estado_do_banco() {
  aws lightsail get-relational-database --region "$REGIAO" --relational-database-name "$NOME_LS" \
    --query "relationalDatabase.state" --output text
}

endereco_do_banco() {
  aws lightsail get-relational-database --region "$REGIAO" --relational-database-name "$NOME_LS" \
    --query "relationalDatabase.masterEndpoint.address" --output text
}

# Espera o estado available, lendo a cada 30 s, até ESPERA_MAX_S. O Lightsail não tem "aws lightsail wait".
esperar_disponivel() {
  local limite=$((SECONDS + ESPERA_MAX_S)) estado
  while :; do
    estado="$(estado_do_banco)"
    if [ "$estado" = "available" ]; then
      passo "banco $NOME_LS disponivel"
      return 0
    fi
    if [ "$SECONDS" -ge "$limite" ]; then
      falhar "o banco $NOME_LS nao ficou disponivel em $((ESPERA_MAX_S / 60)) min (estado: $estado)"
    fi
    passo "estado do banco: $estado, nova leitura em 30 s"
    sleep 30
  done
}

# Confere tudo o que a criação precisa, sem criar nada.
conferir_lightsail() {
  local zonas versao ativo
  zonas="$(aws lightsail get-regions --region "$REGIAO" --include-availability-zones \
    --include-relational-database-availability-zones \
    --query "regions[?name=='$REGIAO'] | [0].relationalDatabaseAvailabilityZones[?state=='available'] | length(@)" \
    --output text)"
  if [ "$zonas" = "0" ] || [ "$zonas" = "None" ]; then
    falhar "o Lightsail nao tem banco gerenciado em $REGIAO"
  fi
  versao="$(aws lightsail get-relational-database-blueprints --region "$REGIAO" \
    --query "blueprints[?blueprintId=='$BLUEPRINT'].engineVersion | [0]" --output text)"
  if [ -z "$versao" ] || [ "$versao" = "None" ]; then
    falhar "o Lightsail em $REGIAO nao oferece o $BLUEPRINT"
  fi
  ativo="$(aws lightsail get-relational-database-bundles --region "$REGIAO" \
    --query "bundles[?bundleId=='$BUNDLE'].isActive | [0]" --output text)"
  if [ "$ativo" != "True" ]; then
    falhar "o plano $BUNDLE nao esta ativo no Lightsail em $REGIAO"
  fi
  passo "Lightsail conferido: banco gerenciado em $REGIAO ($zonas zonas), $BLUEPRINT ($versao), plano $BUNDLE ativo"
  if [ -n "$(banco_existe)" ]; then
    falhar "o banco $NOME_LS ja existe no Lightsail em $REGIAO. O roteiro nao mexe em recurso que ja existe"
  fi
  passo "nome livre: $NOME_LS"
  VERSAO_LS="$versao"
}

mostrar_plano() {
  echo "Plano do Lightsail (nada foi criado):"
  echo "  1- banco $NOME_LS em $REGIAO: $BLUEPRINT ($VERSAO_LS), plano $BUNDLE, banco $BANCO_INICIAL, usuario $USUARIO_MESTRE"
  echo "  2- modo publico ligado (o Lightsail nao filtra por IP), TLS obrigatorio (rds.force_ssl = 1 e sslmode=require)"
  echo "  3- URL no Keychain ($SERVICO_KEYCHAIN/$CONTA_KEYCHAIN), migracao 0001 e prova do aceite"
  echo "Para criar: scripts/aws/criar_banco_lightsail.sh --pode-criar"
}

forcar_tls() {
  if aws lightsail update-relational-database-parameters --region "$REGIAO" --relational-database-name "$NOME_LS" \
    --parameters "parameterName=rds.force_ssl,parameterValue=1,applyMethod=immediate" >/dev/null; then
    passo "rds.force_ssl = 1: o servidor recusa conexao sem TLS"
  else
    echo "AVISO: o Lightsail recusou o rds.force_ssl = 1. A URL continua com sslmode=require, e o cliente do contato so conecta com TLS." >/dev/stderr
  fi
}

criar() {
  local senha_gerada host
  senha_gerada="$(gerar_senha)"
  conferir_formato_senha "$senha_gerada"

  passo "1/5 banco $NOME_LS no Lightsail ($BLUEPRINT, plano $BUNDLE)"
  printf '%s' "$senha_gerada" | aws lightsail create-relational-database --region "$REGIAO" \
    --relational-database-name "$NOME_LS" \
    --relational-database-blueprint-id "$BLUEPRINT" --relational-database-bundle-id "$BUNDLE" \
    --master-database-name "$BANCO_INICIAL" --master-username "$USUARIO_MESTRE" \
    --master-user-password file:///dev/stdin \
    --publicly-accessible \
    --tags "${TAGS_LS[@]}" >/dev/null
  RECURSO_CRIADO=1

  passo "2/5 esperando o banco ficar disponivel (ate $((ESPERA_MAX_S / 60)) min)"
  esperar_disponivel
  host="$(endereco_do_banco)"
  if [ -z "$host" ] || [ "$host" = "None" ]; then
    falhar "o banco $NOME_LS ficou disponivel sem endereco"
  fi

  passo "3/5 URL no Keychain para o endereco $host"
  printf '%s\n' "$senha_gerada" | "$DIR_AWS/guardar_url_keychain.sh" "$host" "$(flag_substituir)"
  senha_gerada=""
  URL_GUARDADA=1

  passo "4/5 TLS obrigatorio no servidor"
  forcar_tls
  esperar_disponivel

  passo "5/5 migracao e prova"
  migrar_e_provar
  resumo
}

trocar_senha() {
  local senha_gerada host
  [ -n "$(banco_existe)" ] || falhar "o banco $NOME_LS nao existe no Lightsail em $REGIAO"
  senha_gerada="$(gerar_senha)"
  conferir_formato_senha "$senha_gerada"
  passo "senha nova no banco $NOME_LS (update-relational-database, aplicada na hora)"
  printf '%s' "$senha_gerada" | aws lightsail update-relational-database --region "$REGIAO" \
    --relational-database-name "$NOME_LS" --master-user-password file:///dev/stdin --apply-immediately >/dev/null
  esperar_disponivel
  host="$(endereco_do_banco)"
  printf '%s\n' "$senha_gerada" | "$DIR_AWS/guardar_url_keychain.sh" "$host" --substituir
  senha_gerada=""
  passo "conferindo a senha nova pelo codigo"
  rodar_com_tentativas versao "$INSTANCIA_CONTATO"
}

resumo() {
  echo "Banco $NOME_LS (versao, plano, modo publico, backup automatico, porta):"
  aws lightsail get-relational-database --region "$REGIAO" --relational-database-name "$NOME_LS" \
    --query "relationalDatabase.[engineVersion, relationalDatabaseBundleId, publiclyAccessible, backupRetentionEnabled, masterEndpoint.port]" \
    --output text
  echo "Endereco: $(endereco_do_banco), porta $PORTA_BANCO, banco $BANCO_INICIAL (a URL com a senha esta so no Keychain)"
}

conferir_ferramentas
conferir_root_e_regiao
case "$MODO" in
  conferir)
    conferir_keychain 0
    conferir_lightsail
    mostrar_plano
    ;;
  criar)
    conferir_keychain 0
    conferir_lightsail
    mostrar_plano
    criar
    ;;
  migrar)
    [ -n "$(banco_existe)" ] || falhar "o banco $NOME_LS nao existe no Lightsail em $REGIAO"
    esperar_disponivel
    migrar_e_provar
    resumo
    ;;
  trocar)
    conferir_keychain 1
    trocar_senha
    ;;
esac
