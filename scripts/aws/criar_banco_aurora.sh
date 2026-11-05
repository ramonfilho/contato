#!/bin/bash
# Cria o banco Postgres do contato (instância venda) na AWS como Aurora PostgreSQL Serverless v2 com pausa
# automática, em São Paulo (sa-east-1). É uma das duas opções que o Ramon escolheu. A outra é
# criar_banco_lightsail.sh, e o RDS padrão na Virgínia só entra se nenhuma das duas atender.
#
# Custo: ver captacao_tarefas_2026-11-04.md, bloco Custo das opções de banco
#
# Decisão dele, 05/11/2026 por volta das 15:15: "Eu fico com o serverless ou com o Light Sale. ou o Postgrease
# padrão que a gente estava usando na Virginia, só se nenhuma dessas duas opções atenderem."
#
# Entrada: a credencial do root no perfil default da CLI da AWS (região sa-east-1), o IP público da casa, lido na
# hora em checkip.amazonaws.com, e o Python do contato com o psycopg (~/.venvs/contato, ou CONTATO_VENV).
# O que acontece com --pode-criar, em ordem:
#   1- confere a credencial do root, a região, o Keychain (autoteste), os nomes livres e a versão do Aurora.
#   2- gera a senha do contato_admin (32 letras e números, módulo secrets do Python), que só existe na memória.
#   3- cria o grupo de segurança contato-venda-pg na VPC padrão, com a porta 5432 aberta só para o IP da casa (/32).
#   4- cria o grupo de sub-redes contato-venda com as sub-redes padrão da VPC padrão (uma por zona).
#   5- cria o cluster contato-venda: Aurora PostgreSQL 16.15, Serverless v2 de 0 a 1 ACU, pausa depois de 300 s sem
#      conexão, armazenamento Aurora Standard, backup de 7 dias, criptografia e proteção contra exclusão ligadas,
#      banco inicial contato e usuário mestre contato_admin. A senha entra pela entrada padrão do comando da AWS
#      (file:///dev/stdin), e assim não aparece na lista de processos.
#   6- grava a URL no Keychain (guardar_url_keychain.sh, senha pela entrada padrão) assim que o endereço existe.
#   7- cria a instância contato-venda-1 (db.serverless, acesso público) e espera o cluster e a instância ficarem
#      disponíveis (aws rds wait).
#   8- aplica a migração pelo comando do código (python -m contato.db migrar venda) e confere a prova do aceite.
# Saída: o banco no ar, a URL no Keychain (serviço contato, conta venda.banco_url) e a prova, que imprime só nomes e
# contagens. A senha nunca é impressa nem gravada em arquivo.
#
# Uso:
#   scripts/aws/criar_banco_aurora.sh                 só confere e mostra o plano, sem criar nada na AWS
#   scripts/aws/criar_banco_aurora.sh --pode-criar    cria, depois do "pode criar" do Ramon
#   scripts/aws/criar_banco_aurora.sh --migrar        só a migração e a prova, num cluster que já existe
#   scripts/aws/criar_banco_aurora.sh --trocar-senha  gera senha nova para o cluster que já existe e regrava o
#                                                     Keychain (o conserto quando a criação parou antes da URL)
# O Keychain já com o item venda.banco_url faz o --pode-criar parar, a não ser com SUBSTITUIR_URL_KEYCHAIN=1.
set -euo pipefail
set +x # a senha passa por variáveis do shell: o rastro de comandos fica desligado mesmo com bash -x

# shellcheck source=scripts/aws/_comum.sh
source "$(dirname "${BASH_SOURCE[0]}")/_comum.sh"

# A versão 16 mais nova de sa-east-1 que aceita capacidade mínima 0 (describe-db-engine-versions, 05/11/2026:
# ServerlessV2FeaturesSupport.MinCapacity 0.0, e db.serverless com armazenamento aurora nas zonas a, b e c).
VERSAO_AURORA="16.15"
CLUSTER="$NOME_AWS"
INSTANCIA_DB="${NOME_AWS}-1"
GRUPO_SEG="${NOME_AWS}-pg"
GRUPO_SUBREDES="$NOME_AWS"
ESCALA="MinCapacity=0,MaxCapacity=1,SecondsUntilAutoPause=300"
TAGS_RDS=(Key=projeto,Value=contato Key=instancia,Value=venda)

MODO="conferir"
case "${1:-}" in
  "") ;;
  --pode-criar) MODO="criar" ;;
  --migrar) MODO="migrar" ;;
  --trocar-senha) MODO="trocar" ;;
  *)
    echo "uso: scripts/aws/criar_banco_aurora.sh [--pode-criar | --migrar | --trocar-senha]" >/dev/stderr
    exit 2
    ;;
esac

ao_sair() {
  local codigo=$?
  if [ "$codigo" -ne 0 ]; then
    if [ -n "$CRIADOS" ]; then
      echo "Criado nesta rodada antes de parar: $CRIADOS." >/dev/stderr
    fi
    if [ "$RECURSO_CRIADO" = "1" ]; then
      if [ "$URL_GUARDADA" = "0" ]; then
        echo "ATENCAO: o cluster $CLUSTER foi criado e a URL nao chegou ao Keychain. A senha gerada morreu com este processo." >/dev/stderr
        echo "Conserto: scripts/aws/criar_banco_aurora.sh --trocar-senha (senha nova no cluster e no Keychain)." >/dev/stderr
      else
        echo "O cluster $CLUSTER existe e a URL esta no Keychain. Para seguir de onde parou:" >/dev/stderr
        echo "  scripts/aws/criar_banco_aurora.sh --migrar" >/dev/stderr
      fi
    fi
  fi
}
trap ao_sair EXIT

cluster_existe() {
  aws rds describe-db-clusters --region "$REGIAO" \
    --query "DBClusters[?DBClusterIdentifier=='$CLUSTER'].DBClusterIdentifier" --output text
}

instancia_existe() {
  aws rds describe-db-instances --region "$REGIAO" \
    --query "DBInstances[?DBInstanceIdentifier=='$INSTANCIA_DB'].DBInstanceIdentifier" --output text
}

endereco_do_cluster() {
  aws rds describe-db-clusters --region "$REGIAO" --db-cluster-identifier "$CLUSTER" \
    --query "DBClusters[0].Endpoint" --output text
}

# Confere tudo o que a criação precisa, sem criar nada. Deixa VPC, SUBREDES_TXT e IP_CASA prontos.
conferir_aurora() {
  local min_acu ofertas quantas
  min_acu="$(aws rds describe-db-engine-versions --region "$REGIAO" --engine aurora-postgresql \
    --engine-version "$VERSAO_AURORA" \
    --query "DBEngineVersions[0].ServerlessV2FeaturesSupport.MinCapacity" --output text)"
  if [ "$min_acu" != "0.0" ]; then
    falhar "o Aurora PostgreSQL $VERSAO_AURORA em $REGIAO nao aceita 0 ACU (minimo lido: $min_acu)"
  fi
  ofertas="$(aws rds describe-orderable-db-instance-options --region "$REGIAO" --engine aurora-postgresql \
    --engine-version "$VERSAO_AURORA" --db-instance-class db.serverless \
    --query "length(OrderableDBInstanceOptions[?StorageType=='aurora'])" --output text)"
  if [ "$ofertas" = "0" ]; then
    falhar "db.serverless com armazenamento Aurora Standard nao esta a venda para a versao $VERSAO_AURORA em $REGIAO"
  fi
  passo "versao conferida: Aurora PostgreSQL $VERSAO_AURORA aceita 0 ACU e db.serverless em $REGIAO"

  VPC="$(aws ec2 describe-vpcs --region "$REGIAO" --filters Name=isDefault,Values=true \
    --query "Vpcs[0].VpcId" --output text)"
  if [ -z "$VPC" ] || [ "$VPC" = "None" ]; then
    falhar "a regiao $REGIAO nao tem VPC padrao"
  fi
  SUBREDES_TXT="$(aws ec2 describe-subnets --region "$REGIAO" \
    --filters "Name=vpc-id,Values=$VPC" Name=default-for-az,Values=true \
    --query "Subnets[].SubnetId" --output text)"
  quantas="$(echo "$SUBREDES_TXT" | wc -w | tr -d ' ')"
  if [ "$quantas" -lt 2 ]; then
    falhar "a VPC padrao $VPC tem $quantas sub-rede padrao, e o grupo de sub-redes do RDS pede pelo menos 2 zonas"
  fi
  passo "rede conferida: VPC padrao $VPC com $quantas sub-redes padrao"

  if [ -n "$(cluster_existe)" ]; then
    falhar "o cluster $CLUSTER ja existe em $REGIAO. O roteiro nao mexe em recurso que ja existe"
  fi
  if [ -n "$(instancia_existe)" ]; then
    falhar "a instancia $INSTANCIA_DB ja existe em $REGIAO"
  fi
  if [ -n "$(aws rds describe-db-subnet-groups --region "$REGIAO" \
    --query "DBSubnetGroups[?DBSubnetGroupName=='$GRUPO_SUBREDES'].DBSubnetGroupName" --output text)" ]; then
    falhar "o grupo de sub-redes $GRUPO_SUBREDES ja existe em $REGIAO"
  fi
  if [ -n "$(aws ec2 describe-security-groups --region "$REGIAO" \
    --filters "Name=vpc-id,Values=$VPC" "Name=group-name,Values=$GRUPO_SEG" \
    --query "SecurityGroups[].GroupId" --output text)" ]; then
    falhar "o grupo de seguranca $GRUPO_SEG ja existe na VPC $VPC"
  fi
  passo "nomes livres: cluster $CLUSTER, instancia $INSTANCIA_DB, sub-redes $GRUPO_SUBREDES, seguranca $GRUPO_SEG"

  IP_CASA="$(ler_ip_casa)"
  passo "IP publico da casa: $(mascarar_ip "$IP_CASA") (a porta $PORTA_BANCO abre so para ele, /32)"
}

mostrar_plano() {
  echo "Plano do Aurora (nada foi criado):"
  echo "  1- grupo de seguranca $GRUPO_SEG na VPC $VPC, entrada tcp $PORTA_BANCO so de $(mascarar_ip "$IP_CASA")/32"
  echo "  2- grupo de sub-redes $GRUPO_SUBREDES: $SUBREDES_TXT"
  echo "  3- cluster $CLUSTER: aurora-postgresql $VERSAO_AURORA, $ESCALA, armazenamento aurora (Standard),"
  echo "     backup 7 dias, criptografia e protecao contra exclusao, banco $BANCO_INICIAL, usuario $USUARIO_MESTRE"
  echo "  4- instancia $INSTANCIA_DB: db.serverless, acesso publico"
  echo "  5- URL no Keychain ($SERVICO_KEYCHAIN/$CONTA_KEYCHAIN), migracao 0001 e prova do aceite"
  echo "Para criar: scripts/aws/criar_banco_aurora.sh --pode-criar"
}

criar() {
  local senha_gerada sg_id host subredes
  senha_gerada="$(gerar_senha)"
  conferir_formato_senha "$senha_gerada"
  read -r -a subredes <<< "$SUBREDES_TXT"

  passo "1/7 grupo de seguranca $GRUPO_SEG"
  sg_id="$(aws ec2 create-security-group --region "$REGIAO" --vpc-id "$VPC" --group-name "$GRUPO_SEG" \
    --description "Postgres do contato venda, porta 5432 so para o IP da casa" \
    --tag-specifications "ResourceType=security-group,Tags=[{Key=projeto,Value=contato},{Key=instancia,Value=venda}]" \
    --query GroupId --output text)"
  anotar_criado "grupo de seguranca $GRUPO_SEG ($sg_id)"
  aws ec2 authorize-security-group-ingress --region "$REGIAO" --group-id "$sg_id" \
    --ip-permissions "IpProtocol=tcp,FromPort=$PORTA_BANCO,ToPort=$PORTA_BANCO,IpRanges=[{CidrIp=$IP_CASA/32,Description=ip-da-casa}]" \
    >/dev/null

  passo "2/7 grupo de sub-redes $GRUPO_SUBREDES"
  aws rds create-db-subnet-group --region "$REGIAO" --db-subnet-group-name "$GRUPO_SUBREDES" \
    --db-subnet-group-description "Sub-redes padrao da VPC padrao, banco do contato venda" \
    --subnet-ids "${subredes[@]}" --tags "${TAGS_RDS[@]}" >/dev/null
  anotar_criado "grupo de sub-redes $GRUPO_SUBREDES"

  passo "3/7 cluster $CLUSTER (Aurora PostgreSQL $VERSAO_AURORA, Serverless v2)"
  host="$(printf '%s' "$senha_gerada" | aws rds create-db-cluster --region "$REGIAO" \
    --db-cluster-identifier "$CLUSTER" \
    --engine aurora-postgresql --engine-version "$VERSAO_AURORA" \
    --database-name "$BANCO_INICIAL" --master-username "$USUARIO_MESTRE" \
    --master-user-password file:///dev/stdin \
    --port "$PORTA_BANCO" \
    --vpc-security-group-ids "$sg_id" --db-subnet-group-name "$GRUPO_SUBREDES" \
    --storage-type aurora --storage-encrypted --deletion-protection \
    --backup-retention-period 7 --copy-tags-to-snapshot \
    --serverless-v2-scaling-configuration "$ESCALA" \
    --tags "${TAGS_RDS[@]}" \
    --query "DBCluster.Endpoint" --output text)"
  RECURSO_CRIADO=1
  anotar_criado "cluster $CLUSTER"

  if [ -z "$host" ] || [ "$host" = "None" ]; then
    passo "4/7 o endereco ainda nao saiu na resposta: esperando o cluster ficar disponivel"
    aws rds wait db-cluster-available --region "$REGIAO" --db-cluster-identifier "$CLUSTER"
    host="$(endereco_do_cluster)"
  fi
  passo "4/7 URL no Keychain para o endereco $host"
  printf '%s\n' "$senha_gerada" | "$DIR_AWS/guardar_url_keychain.sh" "$host" "$(flag_substituir)"
  senha_gerada=""
  URL_GUARDADA=1

  passo "5/7 esperando o cluster ficar disponivel (aws rds wait, ate 30 min)"
  aws rds wait db-cluster-available --region "$REGIAO" --db-cluster-identifier "$CLUSTER"

  passo "6/7 instancia $INSTANCIA_DB (db.serverless, acesso publico)"
  aws rds create-db-instance --region "$REGIAO" --db-instance-identifier "$INSTANCIA_DB" \
    --db-cluster-identifier "$CLUSTER" --engine aurora-postgresql --db-instance-class db.serverless \
    --publicly-accessible --tags "${TAGS_RDS[@]}" >/dev/null
  anotar_criado "instancia $INSTANCIA_DB"
  aws rds wait db-instance-available --region "$REGIAO" --db-instance-identifier "$INSTANCIA_DB"

  passo "7/7 migracao e prova"
  migrar_e_provar
  resumo
}

trocar_senha() {
  local senha_gerada host
  [ -n "$(cluster_existe)" ] || falhar "o cluster $CLUSTER nao existe em $REGIAO"
  senha_gerada="$(gerar_senha)"
  conferir_formato_senha "$senha_gerada"
  passo "senha nova no cluster $CLUSTER (modify-db-cluster, aplicada na hora)"
  printf '%s' "$senha_gerada" | aws rds modify-db-cluster --region "$REGIAO" --db-cluster-identifier "$CLUSTER" \
    --master-user-password file:///dev/stdin --apply-immediately >/dev/null
  aws rds wait db-cluster-available --region "$REGIAO" --db-cluster-identifier "$CLUSTER"
  host="$(endereco_do_cluster)"
  printf '%s\n' "$senha_gerada" | "$DIR_AWS/guardar_url_keychain.sh" "$host" --substituir
  senha_gerada=""
  passo "conferindo a senha nova pelo codigo"
  rodar_com_tentativas versao "$INSTANCIA_CONTATO"
}

resumo() {
  echo "Cluster $CLUSTER (versao, criptografia, protecao contra exclusao, dias de backup, ACU minimo, ACU maximo, segundos ate pausar):"
  aws rds describe-db-clusters --region "$REGIAO" --db-cluster-identifier "$CLUSTER" \
    --query "DBClusters[0].[EngineVersion, StorageEncrypted, DeletionProtection, BackupRetentionPeriod, ServerlessV2ScalingConfiguration.MinCapacity, ServerlessV2ScalingConfiguration.MaxCapacity, ServerlessV2ScalingConfiguration.SecondsUntilAutoPause]" \
    --output text
  echo "Endereco: $(endereco_do_cluster), porta $PORTA_BANCO, banco $BANCO_INICIAL (a URL com a senha esta so no Keychain)"
}

conferir_ferramentas
conferir_root_e_regiao
case "$MODO" in
  conferir)
    conferir_keychain 0
    conferir_aurora
    mostrar_plano
    ;;
  criar)
    conferir_keychain 0
    conferir_aurora
    mostrar_plano
    criar
    ;;
  migrar)
    [ -n "$(cluster_existe)" ] || falhar "o cluster $CLUSTER nao existe em $REGIAO"
    aws rds wait db-instance-available --region "$REGIAO" --db-instance-identifier "$INSTANCIA_DB"
    migrar_e_provar
    resumo
    ;;
  trocar)
    conferir_keychain 1
    trocar_senha
    ;;
esac
