#!/bin/bash
# Cria o banco Postgres do contato (instância venda) no RDS da AWS, na Virgínia (us-east-1), grava a URL de conexão
# no Keychain do Mac e aplica a migração 0001 pelo comando do próprio código.
#
# Custo: US$ 17,63 por mês, uns R$ 96 com a PTAX de venda de 05/11/2026 (R$ 5,4621), pago pelos créditos do plano
# gratuito da conta até 02/05/2027. A conta veio da Pricing API da AWS em 05/11/2026: a db.t4g.micro Single-AZ custa
# US$ 0,016 por hora (US$ 11,68 em 730 horas), os 20 GB de gp3 custam US$ 0,115 por GB-mês (US$ 2,30) e o IPv4
# público custa US$ 0,005 por hora (US$ 3,65). O backup automático é grátis até o tamanho do disco. A conta inteira
# está no bloco "Custo das opções de banco" de captacao_tarefas_2026-11-04.md, na pasta estrategia/escritorio_2026-10
# do projeto empregabilidade.
#
# Decisão do Ramon, 05/11/2026 às 15:16: "pode criar o RDS na Virgínia". Em abril de 2027, junto com a troca para o
# plano pago, o banco muda para o Lightsail em São Paulo (tarefa 21 da mesma lista).
#
# Entrada: a credencial do root no perfil default da CLI (aws login), o IP público da casa (checkip.amazonaws.com) e
# o Python do contato em ~/.venvs/contato (ou na variável CONTATO_VENV).
# O que acontece, em ordem. Cada passo pula o que já existe, então o roteiro pode rodar de novo sem estragar nada:
#   1- confere o root, a VPC padrão da região e a versão 16 mais nova que o RDS oferece para a db.t4g.micro em gp3.
#   2- cria o grupo de segurança contato-venda-db, com a porta 5432 aberta só para o IP da casa (/32).
#   3- gera a senha mestre (módulo secrets do Python, 32 letras e números) e grava no Keychain, no item que o código
#      lê (serviço contato, conta venda.banco_url), uma URL provisória com o host pendente.invalid, que nunca
#      resolve. Assim a senha já está guardada antes de a instância existir.
#   4- cria a instância contato-venda: db.t4g.micro, uma zona só, 20 GB de gp3 sem autoscaling de disco, acesso
#      público, criptografia, backup automático de 7 dias (nota em RETENCAO_BACKUP_DIAS),
#      proteção contra exclusão, Performance Insights e monitoramento
#      avançado desligados, banco inicial contato e usuário mestre contato_admin. A senha chega à CLI pela entrada
#      padrão (--master-user-password file:///dev/stdin), e por isso não aparece na lista de processos.
#   5- espera a instância ficar disponível (aws rds wait), troca o host provisório pelo endereço real na URL do
#      Keychain e confere que o item existe.
#   6- aplica a migração pelo código (python -m contato.db migrar venda) e prova as 15 tabelas e as 4 visões da
#      migração 0001 no banco novo, imprimindo só nomes e contagens.
# Saída: o banco no ar, a URL no Keychain e as linhas da prova. A senha e a URL com senha nunca são impressas nem
# gravadas em arquivo: elas só passam por variáveis do Python e pela entrada padrão do security e da aws.
#
# Uso:
#   scripts/aws/criar_banco_rds.sh
# Se a espera do passo 5 passar do tempo do terminal, basta rodar de novo: a instância que já existe não é criada
# outra vez, e a senha continua no Keychain.
set -euo pipefail
set +x # o rastro de comandos fica desligado mesmo com bash -x

REGIAO="us-east-1"
NOME_AWS="contato-venda"
GRUPO="contato-venda-db"
CLASSE="db.t4g.micro"
DISCO_GB="20"
# O backup automático guarda 7 dias desde 11/12/2026, por decisão do Ramon desse dia às 07:31. Na instância que já
# existia a troca foi feita no mesmo dia, sem reinício, com
# aws rds modify-db-instance --db-instance-identifier contato-venda --backup-retention-period 7 --apply-immediately.
# Na criação, em 05/11/2026 às 15:24, o pedido com 7 dias voltou com FreeTierRestrictionError ("The specified backup
# retention period exceeds the maximum available to free tier customers"), e o valor ficou em 1 dia até 11/12/2026,
# quando a nuvem aceitou os 7 dias.
RETENCAO_BACKUP_DIAS="7"
BANCO="contato"
USUARIO="contato_admin"
PORTA="5432"
INSTANCIA_CONTATO="venda"

# O item do Keychain que o código lê: o segredo banco_url de instancias/venda.toml, que contato/segredos.py procura
# primeiro na variável CONTATO_VENDA_BANCO_URL e depois no serviço "contato", conta "venda.banco_url".
SERVICO_KEYCHAIN="contato"
CONTA_KEYCHAIN="venda.banco_url"
HOST_PROVISORIO="pendente.invalid"

DIR_AWS="$(cd "$(dirname "${BASH_SOURCE[0]}")" || exit 1 ; pwd -P)"
RAIZ="$(cd "$DIR_AWS/../.." || exit 1 ; pwd -P)"
VENV="${CONTATO_VENV:-$HOME/.venvs/contato}"
PY="$VENV/bin/python"
export AWS_PAGER=""

falhar() {
  echo "PAROU: $*" >/dev/stderr
  exit 3
}

passo() {
  echo "[$(date '+%H:%M:%S')] $*"
}

rds() {
  aws rds "$@" --region "$REGIAO"
}

ec2() {
  aws ec2 "$@" --region "$REGIAO"
}

# O host gravado hoje no item do Keychain ("ausente" sem o item). Só o host sai do Python, nunca a URL.
host_no_keychain() {
  python3 - "$SERVICO_KEYCHAIN" "$CONTA_KEYCHAIN" <<'PY'
import subprocess
import sys
from urllib.parse import urlsplit

servico, conta = sys.argv[1:3]
lido = subprocess.run(
    ["security", "find-generic-password", "-s", servico, "-a", conta, "-w"],
    capture_output=True, text=True, timeout=30, check=False,
)
valor = lido.stdout.strip() if lido.returncode == 0 else ""
if not valor:
    print("ausente")
else:
    try:
        print(urlsplit(valor).hostname or "invalido")
    except ValueError:
        print("invalido")
valor = ""
PY
}

# ---------------------------------------------------------------------------------------------------------------
# 1- Ferramentas, credencial, VPC e versão.

for programa in aws python3 security curl; do
  command -v "$programa" >/dev/null || falhar "falta o programa $programa"
done
[ -x "$PY" ] || falhar "Python do contato nao encontrado em $PY (defina CONTATO_VENV)"
[ -z "${AWS_ACCESS_KEY_ID:-}" ] || falhar "AWS_ACCESS_KEY_ID no ambiente passaria por cima do perfil default"
[ "${AWS_PROFILE:-default}" = "default" ] || falhar "o roteiro roda so com o perfil default (AWS_PROFILE=$AWS_PROFILE)"
[ -z "${CONTATO_VENDA_BANCO_URL:-}" ] || falhar "CONTATO_VENDA_BANCO_URL no ambiente passaria por cima do Keychain"

ARN="$(aws sts get-caller-identity --region "$REGIAO" --query Arn --output text)"
case "$ARN" in
  *:root) ;;
  *) falhar "a credencial do perfil default nao e a do root da conta" ;;
esac
ARN=""
passo "AWS conferida: perfil default, credencial do root, regiao $REGIAO"

VPC="$(ec2 describe-vpcs --filters Name=isDefault,Values=true --query 'Vpcs[0].VpcId' --output text)"
[[ "$VPC" =~ ^vpc-[0-9a-f]+$ ]] || falhar "a regiao $REGIAO nao tem VPC padrao"
passo "VPC padrao: $VPC"

ESTADO="$(rds describe-db-instances --query "DBInstances[?DBInstanceIdentifier=='$NOME_AWS'].DBInstanceStatus" --output text)"

if [ -z "$ESTADO" ]; then
  VERSAO="$(rds describe-db-engine-versions --engine postgres \
    --query "DBEngineVersions[?starts_with(EngineVersion, '16.')].EngineVersion" --output text \
    | tr '\t' '\n' | sort -t. -k1,1n -k2,2n | tail -n 1)"
  [[ "$VERSAO" =~ ^16\.[0-9]+$ ]] || falhar "o RDS nao devolveu nenhuma versao 16 do PostgreSQL em $REGIAO"
  OFERTAS="$(rds describe-orderable-db-instance-options --engine postgres --engine-version "$VERSAO" \
    --db-instance-class "$CLASSE" --query "length(OrderableDBInstanceOptions[?StorageType=='gp3'])" --output text)"
  [ "$OFERTAS" != "0" ] || falhar "a $CLASSE com gp3 nao esta a venda para o PostgreSQL $VERSAO em $REGIAO"
  passo "versao: PostgreSQL $VERSAO, a 16 mais nova do RDS em $REGIAO, com $CLASSE e gp3"
else
  VERSAO="$(rds describe-db-instances --db-instance-identifier "$NOME_AWS" \
    --query 'DBInstances[0].EngineVersion' --output text)"
  passo "a instancia $NOME_AWS ja existe (estado $ESTADO, PostgreSQL $VERSAO), e o roteiro segue dela"
fi

# ---------------------------------------------------------------------------------------------------------------
# 2- Grupo de segurança: a porta 5432 aberta só para o IP da casa.

IP="$(curl -s --max-time 10 https://checkip.amazonaws.com | tr -d '[:space:]')"
[[ "$IP" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] || falhar "nao deu para ler o IP publico da casa em checkip.amazonaws.com"
IP_MASCARADO="${IP%.*.*}.x.x"

GRUPO_ID="$(ec2 describe-security-groups --filters "Name=group-name,Values=$GRUPO" "Name=vpc-id,Values=$VPC" \
  --query 'SecurityGroups[0].GroupId' --output text)"
if [ -z "$GRUPO_ID" ] || [ "$GRUPO_ID" = "None" ]; then
  GRUPO_ID="$(ec2 create-security-group --group-name "$GRUPO" --vpc-id "$VPC" \
    --description "Postgres do contato (venda): porta 5432 so para o IP da casa" \
    --tag-specifications 'ResourceType=security-group,Tags=[{Key=projeto,Value=contato},{Key=instancia,Value=venda}]' \
    --query GroupId --output text)"
  passo "grupo de seguranca $GRUPO criado: $GRUPO_ID"
else
  passo "grupo de seguranca $GRUPO ja existe: $GRUPO_ID"
fi
[[ "$GRUPO_ID" =~ ^sg-[0-9a-f]+$ ]] || falhar "grupo de seguranca fora do formato: $GRUPO_ID"

LIBERADOS="$(ec2 describe-security-group-rules --filters "Name=group-id,Values=$GRUPO_ID" \
  --query 'SecurityGroupRules[?IsEgress==`false`].CidrIpv4' --output text)"
if printf '%s\n' $LIBERADOS | grep -xF "$IP/32" >/dev/null; then
  passo "a porta $PORTA ja esta liberada para o IP da casa ($IP_MASCARADO/32)"
else
  ec2 authorize-security-group-ingress --group-id "$GRUPO_ID" --protocol tcp --port "$PORTA" --cidr "$IP/32" >/dev/null
  passo "porta $PORTA liberada so para o IP da casa ($IP_MASCARADO/32)"
fi
REGRAS="$(ec2 describe-security-group-rules --filters "Name=group-id,Values=$GRUPO_ID" \
  --query 'length(SecurityGroupRules[?IsEgress==`false`])' --output text)"
passo "regras de entrada no grupo: $REGRAS"
IP=""

# ---------------------------------------------------------------------------------------------------------------
# 3 e 4- Senha mestre no Keychain e a instância.

HOST_ATUAL="$(host_no_keychain)"
if [ -z "$ESTADO" ]; then
  case "$HOST_ATUAL" in
    ausente | "$HOST_PROVISORIO") ;;
    *) falhar "o Keychain ja tem $SERVICO_KEYCHAIN/$CONTA_KEYCHAIN apontando para $HOST_ATUAL (outro banco?). Confira antes de criar" ;;
  esac
  passo "criando a instancia $NOME_AWS ($CLASSE, PostgreSQL $VERSAO, ${DISCO_GB} GB gp3, uma zona)"
  python3 - "$SERVICO_KEYCHAIN" "$CONTA_KEYCHAIN" "$USUARIO" "$PORTA" "$BANCO" "$HOST_PROVISORIO" "$REGIAO" \
    "$NOME_AWS" "$CLASSE" "$VERSAO" "$DISCO_GB" "$RETENCAO_BACKUP_DIAS" "$GRUPO_ID" <<'PY'
import secrets
import string
import subprocess
import sys

(servico, conta, usuario, porta, banco, host_provisorio, regiao, nome, classe, versao, disco, retencao,
 grupo) = sys.argv[1:14]


def ler() -> str | None:
    lido = subprocess.run(
        ["security", "find-generic-password", "-s", servico, "-a", conta, "-w"],
        capture_output=True, text=True, timeout=30, check=False,
    )
    return lido.stdout.strip() if lido.returncode == 0 else None


def gravar(valor: str) -> None:
    # O comando chega ao security pela entrada padrão: o valor não aparece na lista de processos.
    comando = "add-generic-password -U -s " + servico + " -a " + conta + " -w " + valor + "\n"
    subprocess.run(["security", "-i"], input=comando, capture_output=True, text=True, timeout=30, check=False)
    if ler() != valor:
        print("PAROU: o Keychain nao devolveu o valor gravado em " + servico + "/" + conta, file=sys.stderr)
        sys.exit(3)


alfabeto = string.ascii_letters + string.digits
senha = "".join(secrets.choice(alfabeto) for _ in range(32))
# A URL é montada por concatenação para nenhuma linha deste arquivo ter o formato de URL com senha que o grep de
# segredo da CI procura.
url = "postgresql://" + usuario + ":" + senha + "@" + host_provisorio + ":" + porta + "/" + banco + "?sslmode=require"
gravar(url)
url = ""
print("senha mestre gerada e guardada no Keychain (" + servico + "/" + conta + "), ainda com o host " + host_provisorio)

comando = [
    "aws", "rds", "create-db-instance", "--region", regiao,
    "--db-instance-identifier", nome,
    "--db-instance-class", classe,
    "--engine", "postgres",
    "--engine-version", versao,
    "--allocated-storage", disco,
    "--storage-type", "gp3",
    "--no-multi-az",
    "--publicly-accessible",
    "--storage-encrypted",
    "--backup-retention-period", retencao,
    "--deletion-protection",
    "--no-enable-performance-insights",
    "--monitoring-interval", "0",
    "--db-name", banco,
    "--master-username", usuario,
    "--master-user-password", "file:///dev/stdin",
    "--vpc-security-group-ids", grupo,
    "--port", porta,
    "--copy-tags-to-snapshot",
    "--auto-minor-version-upgrade",
    "--tags", "Key=projeto,Value=contato", "Key=instancia,Value=venda",
    "--query", "DBInstance.DBInstanceStatus",
    "--output", "text",
]
resposta = subprocess.run(comando, input=senha, capture_output=True, text=True, timeout=180, check=False)
saida = (resposta.stdout + " " + resposta.stderr).replace(senha, "***").strip()
senha = ""
if resposta.returncode != 0:
    print("PAROU: a AWS recusou a criacao da instancia: " + saida, file=sys.stderr)
    sys.exit(3)
print("instancia " + nome + " pedida a AWS, estado: " + resposta.stdout.strip())
PY
else
  [ "$HOST_ATUAL" != "ausente" ] || falhar "a instancia $NOME_AWS existe e o Keychain nao tem a senha. Troque a senha mestre com aws rds modify-db-instance antes de seguir"
  passo "a instancia ja existe, e a URL do Keychain aponta para $HOST_ATUAL"
fi

# ---------------------------------------------------------------------------------------------------------------
# 5- Espera, endereço e a URL definitiva no Keychain.

passo "esperando a instancia ficar disponivel (aws rds wait, uns 5 a 15 minutos)"
rds wait db-instance-available --db-instance-identifier "$NOME_AWS"
passo "instancia disponivel"

ENDERECO="$(rds describe-db-instances --db-instance-identifier "$NOME_AWS" --query 'DBInstances[0].Endpoint.Address' --output text)"
[[ "$ENDERECO" =~ ^[a-z0-9.-]+\.rds\.amazonaws\.com$ ]] || falhar "endereco inesperado da instancia: $ENDERECO"

python3 - "$SERVICO_KEYCHAIN" "$CONTA_KEYCHAIN" "$HOST_PROVISORIO" "$ENDERECO" "$USUARIO" "$PORTA" "$BANCO" <<'PY'
import subprocess
import sys
from urllib.parse import urlsplit

servico, conta, host_provisorio, endereco, usuario, porta, banco = sys.argv[1:8]


def ler() -> str | None:
    lido = subprocess.run(
        ["security", "find-generic-password", "-s", servico, "-a", conta, "-w"],
        capture_output=True, text=True, timeout=30, check=False,
    )
    return lido.stdout.strip() if lido.returncode == 0 else None


def gravar(valor: str) -> None:
    comando = "add-generic-password -U -s " + servico + " -a " + conta + " -w " + valor + "\n"
    subprocess.run(["security", "-i"], input=comando, capture_output=True, text=True, timeout=30, check=False)
    if ler() != valor:
        print("PAROU: o Keychain nao devolveu o valor gravado em " + servico + "/" + conta, file=sys.stderr)
        sys.exit(3)


atual = ler() or ""
partes = urlsplit(atual)
if partes.scheme != "postgresql" or partes.username != usuario or not partes.password:
    print("PAROU: o item " + servico + "/" + conta + " nao tem a URL do contato_admin", file=sys.stderr)
    sys.exit(3)
mascarada = "postgresql://" + usuario + ":***@" + endereco + ":" + porta + "/" + banco + "?sslmode=require"
if partes.hostname == endereco:
    atual = ""
    print("a URL do Keychain ja aponta para o banco: " + mascarada)
    sys.exit(0)
if partes.hostname != host_provisorio:
    print("PAROU: o Keychain aponta para outro banco (" + str(partes.hostname) + ")", file=sys.stderr)
    sys.exit(3)
senha = partes.password
atual = ""
nova = "postgresql://" + usuario + ":" + senha + "@" + endereco + ":" + porta + "/" + banco + "?sslmode=require"
senha = ""
gravar(nova)
nova = ""
print("URL gravada no Keychain (servico " + servico + ", conta " + conta + "): " + mascarada)
PY

if security find-generic-password -s "$SERVICO_KEYCHAIN" -a "$CONTA_KEYCHAIN" >/dev/null 2>/dev/null; then
  passo "item $SERVICO_KEYCHAIN/$CONTA_KEYCHAIN presente no Keychain (valor nao lido)"
else
  falhar "o item $SERVICO_KEYCHAIN/$CONTA_KEYCHAIN sumiu do Keychain"
fi

# ---------------------------------------------------------------------------------------------------------------
# 6- Migração pelo código e a prova das 15 tabelas e 4 visões.

passo "migracao: python -m contato.db migrar $INSTANCIA_CONTATO"
for tentativa in 1 2 3 4 5 6; do
  if (cd "$RAIZ" || exit 1 ; "$PY" -m contato.db migrar "$INSTANCIA_CONTATO"); then
    break
  fi
  [ "$tentativa" -lt 6 ] || falhar "a migracao nao passou em 6 tentativas"
  passo "o banco ainda nao respondeu, nova tentativa em 20 s ($tentativa de 6)"
  sleep 20
done

passo "prova: as tabelas e as visoes da migracao 0001 no banco da AWS"
(cd "$RAIZ" || exit 1 ; "$PY" - <<'PY'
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
    servidor = con.execute(
        "SELECT host(inet_server_addr()), current_setting('server_version'), current_database(), current_user"
    ).fetchone()
    destino = db.destino_do_banco(con)
finally:
    con.close()

faltam = [nome for nome in tabelas_0001 + visoes_0001 if nome not in no_banco_tabelas | no_banco_visoes]
print(f"banco: {destino}")
print(f"servidor: endereco interno {servidor[0]}, PostgreSQL {servidor[1]}, banco {servidor[2]}, usuario {servidor[3]}")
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
) || falhar "a prova nao passou (linhas acima)"

passo "pronto: $NOME_AWS em $REGIAO, $CLASSE, PostgreSQL $VERSAO, ${DISCO_GB} GB gp3, grupo $GRUPO_ID ($IP_MASCARADO/32)"
passo "endereco: postgresql://$USUARIO:***@$ENDERECO:$PORTA/$BANCO?sslmode=require"
