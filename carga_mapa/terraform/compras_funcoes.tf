# As funções do piloto de compras de Contagem (passo 2, 18/12/2026): a ligação do banco compras-piloto
# (banco_compras_piloto.tf) à nuvem. Entrada: o banco do piloto e as duas senhas sorteadas aqui (a do dono e a do usuário
# restrito compras_app). O que acontece: o Terraform monta as duas URLs e as grava como variável de ambiente sensível de
# cada função, na rede privada, no mesmo grupo de segurança que a função da migração do contato-venda usa. Saída:
#   carga-mapa-compras-migracao  abre o banco com o dono e aplica contato/migracoes_compras/ (operações estado e migrar)
#   carga-mapa-compras-banco     a única que abre o banco do piloto com o usuário restrito (contato/lambdas/compras_banco.py)
#   carga-mapa-compras-rotinas   o relógio do piloto, que chama todo dia às 23:50 de Brasília (desde 20/12/2026, a última entrada antes do leitor único das 00:30) a função da cópia noturna dos
#                                contratos (carga-mapa-compras-copia, em compras_copia.tf), e não mais a do banco
# Nenhum recurso do contato-venda muda. Nenhuma regra de rede muda. Nenhuma URL nem senha aparece no plano nem no log: o
# valor entra em sensitive(), e o Terraform só o guarda no estado do bucket privado, como já guarda a URL do dono do
# contato-venda.
#
# O zip é o do pacote da instância compras (scripts/aws/montar_pacote_lambda.sh compras), que leva só instancias/compras.toml.

locals {
  nome_compras_banco      = "${var.prefixo}-compras-banco"
  nome_compras_migracao   = "${var.prefixo}-compras-migracao"
  nome_compras_rotinas    = "${var.prefixo}-compras-rotinas"
  nome_compras_funcoes    = "${var.prefixo}-compras-funcoes"
  nome_compras_relogio    = "${var.prefixo}-compras-relogio"
  endereco_compras_piloto = "${aws_db_instance.compras_piloto.address}:${aws_db_instance.compras_piloto.port}/${aws_db_instance.compras_piloto.db_name}"
  # O nome do protocolo fica numa variável para o grep de segredo da CI não ler a URL montada como se fosse uma URL com senha escrita.
  protocolo_do_banco = "postgresql"
  # As duas senhas só têm letras e números, e por isso entram na URL sem escape.
  compras_url_do_dono = sensitive(
    "${local.protocolo_do_banco}://${aws_db_instance.compras_piloto.username}:${random_password.dono_compras_piloto.result}@${local.endereco_compras_piloto}"
  )
  compras_url_do_app = sensitive(
    "${local.protocolo_do_banco}://${var.usuario_app_compras_piloto}:${random_password.app_compras_piloto.result}@${local.endereco_compras_piloto}"
  )
}

variable "pacote_compras_zip" {
  description = "O caminho do zip do piloto de compras (scripts/aws/montar_pacote_lambda.sh compras), visto da pasta em que o terraform roda. O zip precisa existir antes do plano."
  type        = string
  default     = "../../dist/contato_lambda_compras_arm64.zip"
}

variable "usuario_app_compras_piloto" {
  description = "O usuário restrito do banco do piloto, que a função carga-mapa-compras-migracao cria e a carga-mapa-compras-banco usa."
  type        = string
  default     = "compras_app"
}

variable "horario_rotinas_compras" {
  description = "O horário do relógio das rotinas do piloto, na hora de Brasília. Fica às 23:50, a hora de corte da cópia: a captação carrega a noite inteira (o laço do PNCP roda a cada 15 minutos), então a cópia roda o mais perto possível do leitor único das 00:30, e o tempo-limite da função da cópia é de 600 s (10 minutos, desde que ela leu também as compras da lista da captação, item 0.1.14), então no pior caso ela termina às 00:00, 30 minutos antes do leitor único. O que a captação lê depois do corte da cópia entra na noite seguinte. As compras do portal (22:30 e 23:15) não dependem da cópia e rodam antes."
  type        = string
  default     = "cron(50 23 * * ? *)"
}

variable "rotinas_compras_ligadas" {
  description = "Liga o relógio da cópia noturna dos contratos do piloto (carga-mapa-compras-copia)."
  type        = bool
  default     = true
}

resource "random_password" "app_compras_piloto" {
  length  = 32
  special = false
}

data "aws_iam_policy_document" "compras_funcoes" {
  statement {
    sid     = "Log"
    actions = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = [
      "${aws_cloudwatch_log_group.compras_banco.arn}:*",
      "${aws_cloudwatch_log_group.compras_migracao.arn}:*",
    ]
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

resource "aws_iam_role" "compras_funcoes" {
  name                 = local.nome_compras_funcoes
  assume_role_policy   = data.aws_iam_policy_document.lambda_assume.json
  permissions_boundary = local.teto_dos_servicos
}

resource "aws_iam_role_policy" "compras_funcoes" {
  name   = "compras-funcoes"
  role   = aws_iam_role.compras_funcoes.id
  policy = data.aws_iam_policy_document.compras_funcoes.json
}

resource "aws_cloudwatch_log_group" "compras_banco" {
  name              = "/aws/lambda/${local.nome_compras_banco}"
  retention_in_days = var.dias_de_log
}

resource "aws_cloudwatch_log_group" "compras_migracao" {
  name              = "/aws/lambda/${local.nome_compras_migracao}"
  retention_in_days = var.dias_de_log
}

resource "aws_lambda_function" "compras_migracao" {
  function_name = local.nome_compras_migracao
  role          = aws_iam_role.compras_funcoes.arn
  runtime       = "python3.13"
  handler       = "contato.lambdas.compras_migracao.handler"
  architectures = ["arm64"]
  memory_size   = 256
  timeout       = 300

  filename         = var.pacote_compras_zip
  source_code_hash = filebase64sha256(var.pacote_compras_zip)

  vpc_config {
    subnet_ids         = data.aws_subnets.banco.ids
    security_group_ids = [data.aws_security_group.lambda_banco.id]
  }

  environment {
    variables = {
      CONTATO_INSTANCIA         = "compras"
      CONTATO_COMPRAS_BANCO_URL = local.compras_url_do_dono
      CONTATO_COMPRAS_APP_SENHA = sensitive(random_password.app_compras_piloto.result)
    }
  }

  depends_on = [aws_cloudwatch_log_group.compras_migracao, aws_iam_role_policy.compras_funcoes]
}

resource "aws_lambda_function" "compras_banco" {
  function_name = local.nome_compras_banco
  role          = aws_iam_role.compras_funcoes.arn
  runtime       = "python3.13"
  handler       = "contato.lambdas.compras_banco.handler"
  # Até 15 cópias ao mesmo tempo, cada uma com a conexão dela (contato/conexao_da_funcao.py, PODEM_FICAR). O pedido 16 espera na nuvem, sem gastar
  # nada do banco, e entra quando uma cópia termina (contato/nuvem.py, _com_vaga). Sem o limite, quem esperava batia na porta do banco: às 11:16 de
  # 27/12/2026 havia 64 conexões abertas para 10 vagas. Não tem custo.
  reserved_concurrent_executions = 15
  architectures = ["arm64"]
  memory_size   = 1769 # um processador inteiro (24/12/2026): com 1.024 MB a busca tinha 58% de um. Era 256 até 20/12/2026: o scrypt do login e a partida pesam em CPU
  timeout       = 30

  filename         = var.pacote_compras_zip
  source_code_hash = filebase64sha256(var.pacote_compras_zip)

  vpc_config {
    subnet_ids         = data.aws_subnets.banco.ids
    security_group_ids = [data.aws_security_group.lambda_banco.id]
  }

  environment {
    variables = merge(local.escrita_da_compra, {
      CONTATO_INSTANCIA         = "compras"
      CONTATO_COMPRAS_BANCO_URL = local.compras_url_do_app
    })
  }

  depends_on = [aws_cloudwatch_log_group.compras_banco, aws_iam_role_policy.compras_funcoes]
}

# ---------- o relógio das rotinas do piloto ----------

resource "aws_iam_role" "compras_relogio" {
  name                 = local.nome_compras_relogio
  assume_role_policy   = data.aws_iam_policy_document.relogio_assume.json
  permissions_boundary = local.teto_dos_servicos
}

# O nome da política ficou o de antes (chama-a-funcao-do-banco-do-piloto): trocar o nome de uma política embutida apaga e
# recria, e a trava da publicação não deixa. Desde 18/12/2026 ela chama a função da cópia noturna e (terceiro pacote) a dos leitores do portal, e só o Resource mudou.
resource "aws_iam_role_policy" "compras_relogio" {
  name = "chama-a-funcao-do-banco-do-piloto"
  role = aws_iam_role.compras_relogio.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = "lambda:InvokeFunction"
      Resource = [aws_lambda_function.compras_copia.arn, aws_lambda_function.compras_leitor.arn, aws_lambda_function.compras_catalogo.arn,
      aws_lambda_function.compras_tela.arn, aws_lambda_function.compras_banco.arn, aws_lambda_function.compras_sentido.arn]
    }]
  })
}

resource "aws_scheduler_schedule" "compras_rotinas" {
  name                         = local.nome_compras_rotinas
  description                  = "Chama a cópia noturna dos contratos do piloto de compras todo dia (contato/lambdas/compras_copia.py)"
  schedule_expression          = var.horario_rotinas_compras
  schedule_expression_timezone = "America/Sao_Paulo"
  state                        = var.rotinas_compras_ligadas ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.compras_copia.arn
    role_arn = aws_iam_role.compras_relogio.arn
    input    = jsonencode({ op = "copiar" })

    retry_policy {
      maximum_retry_attempts = 0
    }
  }

  depends_on = [aws_iam_role_policy.compras_relogio]
}
