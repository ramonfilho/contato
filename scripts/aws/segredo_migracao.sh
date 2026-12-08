#!/usr/bin/env bash
# segredo_migracao.sh [venda]: grava na função da migração (carga-mapa-migracao) a URL do usuário dono do banco.
# Roda no Mac, uma vez depois de a função nascer e de novo quando a senha do dono trocar, com login de administrador.
#
# Entrada: a URL do dono no Keychain do Mac (item <instancia>.banco_url, lido pelo contato.segredos) e a sessão do
#   perfil da AWS (o padrão é ramon-admin).
# O que acontece: a URL vai do Keychain para a variável CONTATO_<INSTANCIA>_BANCO_URL da função, pela entrada padrão
#   do comando da AWS. Ela não aparece na linha de comando, na tela, em arquivo do Mac nem no repositório. O
#   Terraform lê a função a cada plano, então o valor fica também no estado dele, no bucket privado e criptografado.
# Saída: o nome da função, o estado da troca e os NOMES das variáveis dela. Sai 1 quando o Keychain não tem a URL.
#
# Por que a URL fica na variável da função: dentro da rede privada a função não alcança o Parameter Store (a VPC padrão
# não tem NAT nem ponto de acesso), e é assim que a Lambda banco do contato já recebe a URL do usuário restrito.
set -euo pipefail

INSTANCIA="${1:-venda}"
FUNCAO="${CARGA_FUNCAO_MIGRACAO:-carga-mapa-migracao}"
PERFIL="${AWS_PROFILE:-ramon-admin}"
REGIAO="${AWS_REGION:-us-east-1}"
RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"
PYTHON="${CONTATO_PYTHON:-$HOME/.venvs/contato/bin/python}"
[ -x "$PYTHON" ] || PYTHON="python3"

cd "$RAIZ"
# As variáveis entram pelo parâmetro --environment, lido da entrada padrão. O --cli-input-json não lê da entrada padrão
# no AWS CLI 2.39: ele devolve "Invalid JSON received" mesmo com o JSON certo (medido em 08/12/2026, com um comando só
# de leitura), e o parâmetro comum lê.
"$PYTHON" - "$INSTANCIA" <<'PY' | aws lambda update-function-configuration \
  --profile "$PERFIL" --region "$REGIAO" --function-name "$FUNCAO" --environment file:///dev/stdin \
  --query '{funcao: FunctionName, estado: LastUpdateStatus, variaveis: keys(Environment.Variables)}' --output json
import json
import sys

from contato import segredos

instancia = sys.argv[1]
url = segredos.keychain(instancia, "banco_url")
if not url:
    print(f"sem a URL do dono no Keychain (item {instancia}.banco_url)", file=sys.stderr)
    sys.exit(1)
variaveis = {"CONTATO_INSTANCIA": instancia, f"CONTATO_{instancia.upper()}_BANCO_URL": url}
print(json.dumps({"Variables": variaveis}))
PY
aws lambda wait function-updated --profile "$PERFIL" --region "$REGIAO" --function-name "$FUNCAO"
echo "a função $FUNCAO tem a URL do dono da instância $INSTANCIA"
