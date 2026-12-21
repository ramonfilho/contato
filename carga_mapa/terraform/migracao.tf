# A função da migração do banco, dentro da rede privada (decisão de 08/12/2026). Entrada: o workflow de publicação
# chama a função depois do terraform apply, com {"op": "migrar"}. O que acontece: ela abre o RDS com o usuário dono,
# aplica as migrações do pacote que faltam e concede as permissões da carga ao usuário restrito
# (contato/lambdas/migracao.py). Saída: a versão do banco antes e depois, e o que foi concedido.
#
# A função mora no mesmo lugar da rede que a Lambda banco do contato: a sub-rede padrão da zona do banco e o grupo de
# segurança que o grupo do RDS já aceita na porta 5432. Por isso nenhuma regra de rede muda aqui. Dentro da VPC ela
# não alcança a internet nem os serviços da AWS (a VPC padrão não tem NAT), e por isso a URL do dono fica na variável
# de ambiente da própria função, gravada uma vez por um administrador (scripts/aws/segredo_migracao.sh). Com o
# ignore_changes abaixo o Terraform não escreve nem apaga essa variável. Ele continua lendo a função a cada plano, e
# por isso o valor aparece no estado, que fica no bucket privado e criptografado.

locals {
  nome_migracao = "${var.prefixo}-migracao"
}

data "aws_subnets" "banco" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.padrao.id]
  }

  filter {
    name   = "default-for-az"
    values = ["true"]
  }

  filter {
    name   = "availability-zone"
    values = [var.zona_do_banco]
  }
}

data "aws_security_group" "lambda_banco" {
  name   = var.nome_sg_lambda_banco
  vpc_id = data.aws_vpc.padrao.id
}

data "aws_iam_policy_document" "migracao" {
  statement {
    sid       = "Log"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.migracao.arn}:*"]
  }

  # A Lambda dentro da VPC cria e solta a própria interface de rede. A AWS não aceita restrição por recurso aqui.
  statement {
    sid = "InterfaceDeRede"
    actions = [
      "ec2:CreateNetworkInterface", "ec2:DescribeNetworkInterfaces", "ec2:DeleteNetworkInterface",
      "ec2:DescribeSubnets", "ec2:AssignPrivateIpAddresses", "ec2:UnassignPrivateIpAddresses",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_role" "migracao" {
  name                 = local.nome_migracao
  assume_role_policy   = data.aws_iam_policy_document.lambda_assume.json
  permissions_boundary = local.teto_dos_servicos
}

resource "aws_iam_role_policy" "migracao" {
  name   = "migracao"
  role   = aws_iam_role.migracao.id
  policy = data.aws_iam_policy_document.migracao.json
}

resource "aws_cloudwatch_log_group" "migracao" {
  name              = "/aws/lambda/${local.nome_migracao}"
  retention_in_days = var.dias_de_log
}

resource "aws_lambda_function" "migracao" {
  function_name = local.nome_migracao
  role          = aws_iam_role.migracao.arn
  runtime       = "python3.13"
  handler       = "contato.lambdas.migracao.handler"
  architectures = ["arm64"]
  memory_size   = 256
  # Cada migração espera até 30 s por uma trava do banco (LOCK_TIMEOUT_MS do contato/db.py). Desde 20/12/2026 o limite é 900 s, o
  # máximo da Lambda, porque as migrações 0028 e 0029 da busca de compra parecida montam índice e tabela sobre as 3,4 milhões de
  # linhas da publicacao (167 s e 118 s numa máquina de 10 núcleos, uns 8 a 13 minutos esperados no banco de 1 GB). As operações em
  # lote (refazer_busca_dos_termos e recalcular_marcas) continuam parando aos 300 s (LIMITE_DOS_LOTES_MS do contato/lambdas/migracao.py).
  timeout = 900

  # O mesmo zip das funções banco e porta (scripts/aws/montar_pacote_lambda.sh venda), montado antes do plano.
  filename         = var.pacote_funcoes_zip
  source_code_hash = filebase64sha256(var.pacote_funcoes_zip)

  vpc_config {
    subnet_ids         = data.aws_subnets.banco.ids
    security_group_ids = [data.aws_security_group.lambda_banco.id]
  }

  environment {
    variables = {
      CONTATO_INSTANCIA = "venda"
    }
  }

  # A URL do usuário dono entra na variável de ambiente por fora, com login de administrador. O Terraform não a
  # escreve nem a apaga, mas a lê junto com a função, e o valor fica no estado.
  lifecycle {
    ignore_changes = [environment]
  }

  depends_on = [aws_cloudwatch_log_group.migracao, aws_iam_role_policy.migracao]
}
