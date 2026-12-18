# As duas funções que abrem o banco do piloto, dentro da rede privada, no mesmo desenho da captação: a da migração usa
# o usuário dono (como a carga-mapa-migracao), e a do banco usa o usuário restrito (como a contato-venda-banco).
# Toda outra peça do piloto chama a função do banco e nunca abre o banco.
#
# O código nasce provisório. A publicação troca só o código das duas (lambda:UpdateFunctionCode, numa PR futura da
# política do papel github-publica-captacao, que o teto da publicação já permite para contato-*), e o lifecycle abaixo
# faz o Terraform desta pasta ignorar essa troca.

data "aws_iam_policy" "teto_dos_servicos" {
  name = var.teto_dos_servicos
}

data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

# O código provisório, o mesmo arquivo nos dois caminhos que os handlers de verdade vão ocupar.
data "archive_file" "provisorio" {
  type        = "zip"
  output_path = "${path.module}/.terraform/funcoes_provisorias.zip"

  source {
    content  = "# Pacote provisório do piloto de compras (infra/banco_piloto/provisorio.py).\n"
    filename = "contato/__init__.py"
  }

  source {
    content  = "# Pacote provisório do piloto de compras (infra/banco_piloto/provisorio.py).\n"
    filename = "contato/lambdas/__init__.py"
  }

  source {
    content  = file("${path.module}/provisorio.py")
    filename = "contato/lambdas/migracao.py"
  }

  source {
    content  = file("${path.module}/provisorio.py")
    filename = "contato/lambdas/banco.py"
  }
}

# ---------- a função da migração (usuário dono) ----------

resource "aws_iam_role" "migracao" {
  name                 = "contato-${var.instancia}-migracao"
  assume_role_policy   = data.aws_iam_policy_document.lambda_assume.json
  permissions_boundary = data.aws_iam_policy.teto_dos_servicos.arn
}

resource "aws_cloudwatch_log_group" "migracao" {
  name              = "/aws/lambda/contato-${var.instancia}-migracao"
  retention_in_days = var.dias_de_log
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

resource "aws_iam_role_policy" "migracao" {
  name   = "migracao"
  role   = aws_iam_role.migracao.id
  policy = data.aws_iam_policy_document.migracao.json
}

resource "aws_lambda_function" "migracao" {
  function_name = "contato-${var.instancia}-migracao"
  role          = aws_iam_role.migracao.arn
  runtime       = "python3.13"
  handler       = "contato.lambdas.migracao.handler"
  architectures = ["arm64"]
  memory_size   = 256
  # Cada migração espera até 30 s por uma trava do banco (LOCK_TIMEOUT_MS do contato/db.py). 5 minutos cobrem várias.
  timeout = 300

  filename         = data.archive_file.provisorio.output_path
  source_code_hash = data.archive_file.provisorio.output_base64sha256

  vpc_config {
    subnet_ids         = data.aws_subnets.zona.ids
    security_group_ids = [aws_security_group.funcoes.id]
  }

  # A URL do dono e a URL do restrito. A primeira migração do piloto cria o usuário restrito com a senha da segunda.
  environment {
    variables = {
      CONTATO_INSTANCIA                   = var.instancia
      (local.variavel_url)                = local.url_do_dono
      "${local.variavel_url}_DO_RESTRITO" = local.url_restrita
    }
  }

  lifecycle {
    ignore_changes = [filename, source_code_hash]
  }

  depends_on = [aws_cloudwatch_log_group.migracao, aws_iam_role_policy.migracao]
}

# ---------- a função do banco (usuário restrito) ----------

resource "aws_iam_role" "banco" {
  name                 = "contato-${var.instancia}-banco"
  assume_role_policy   = data.aws_iam_policy_document.lambda_assume.json
  permissions_boundary = data.aws_iam_policy.teto_dos_servicos.arn
}

resource "aws_cloudwatch_log_group" "banco" {
  name              = "/aws/lambda/contato-${var.instancia}-banco"
  retention_in_days = var.dias_de_log
}

data "aws_iam_policy_document" "banco" {
  statement {
    sid       = "Log"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.banco.arn}:*"]
  }

  statement {
    sid = "InterfaceDeRede"
    actions = [
      "ec2:CreateNetworkInterface", "ec2:DescribeNetworkInterfaces", "ec2:DeleteNetworkInterface",
      "ec2:DescribeSubnets", "ec2:AssignPrivateIpAddresses", "ec2:UnassignPrivateIpAddresses",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "banco" {
  name   = "banco"
  role   = aws_iam_role.banco.id
  policy = data.aws_iam_policy_document.banco.json
}

resource "aws_lambda_function" "banco" {
  function_name = "contato-${var.instancia}-banco"
  role          = aws_iam_role.banco.arn
  runtime       = "python3.13"
  handler       = "contato.lambdas.banco.handler"
  architectures = ["arm64"]
  memory_size   = 256
  # O mesmo tempo da contato-venda-banco.
  timeout = 15

  filename         = data.archive_file.provisorio.output_path
  source_code_hash = data.archive_file.provisorio.output_base64sha256

  vpc_config {
    subnet_ids         = data.aws_subnets.zona.ids
    security_group_ids = [aws_security_group.funcoes.id]
  }

  environment {
    variables = {
      CONTATO_INSTANCIA    = var.instancia
      (local.variavel_url) = local.url_restrita
    }
  }

  lifecycle {
    ignore_changes = [filename, source_code_hash]
  }

  depends_on = [aws_cloudwatch_log_group.banco, aws_iam_role_policy.banco]
}
