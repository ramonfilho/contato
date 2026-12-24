# A recarga semanal do catálogo federal de itens (CATMAT e CATSER) do piloto de compras de Contagem (19/12/2026).
# Entrada: o zip do piloto (o mesmo das outras funções) e a função do banco do piloto. O que acontece: a fonte oficial
# (repositorio.dados.gov.br) troca os dois CSV todo sábado às 06:00 de Brasília (visto em uma semana só, 19/12/2026). Esta
# função fica FORA da rede privada, sem banco e sem segredo, lê o arquivo em fluxo (uns 80 MB de memória para 130 MB de CSV),
# corta em lotes de até 4 MB e grava pela carga-mapa-compras-banco (operações catalogo.abrir, .gravar e .fechar). O papel dela só
# tem InvokeFunction nessa função, mais o log. Saída: itens do catálogo atualizados, e o que sumiu do arquivo marcado com a data.
# Quatro passadas no fim de semana (sábado 08:00 e 14:00, domingo 08:00 e 14:00): a primeira carrega, e as outras conferem o
# ETag (a assinatura do arquivo na fonte) e saem sem baixar, a não ser que a primeira tenha parado por tempo (a carga retoma pelo
# lote seguinte). Papel do relógio: compras_relogio, de compras_funcoes.tf (a lista da política ganhou esta função).

locals {
  nome_compras_catalogo = "${var.prefixo}-compras-catalogo"
}

variable "horario_catalogo_federal" {
  description = "O relógio da recarga do catálogo federal, na hora de Brasília: sábado e domingo às 08:00 e às 14:00 (a fonte troca os arquivos no sábado às 06:00, e as passadas seguintes só conferem o ETag ou retomam uma carga que parou por tempo)."
  type        = string
  default     = "cron(0 8,14 ? * SAT,SUN *)"
}

variable "catalogo_federal_ligado" {
  description = "Liga o relógio semanal do catálogo federal (carga-mapa-compras-catalogo)."
  type        = bool
  default     = true
}

data "aws_iam_policy_document" "compras_catalogo" {
  statement {
    sid       = "Log"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.compras_catalogo.arn}:*"]
  }

  statement {
    sid       = "ChamaOBancoDoPiloto"
    actions   = ["lambda:InvokeFunction"]
    resources = ["arn:aws:lambda:${var.regiao}:${local.conta}:function:${local.nome_compras_banco}"]
  }

  # A linha de cada rodada mora no banco da captação (item 0.1.18): as operações runs.abrir e runs.fechar da função dele.
  dynamic "statement" {
    for_each = var.funcao_banco == "" ? [] : [var.funcao_banco]
    content {
      sid       = "RegistraARodadaNaCaptacao"
      actions   = ["lambda:InvokeFunction"]
      resources = ["arn:aws:lambda:${var.regiao}:${local.conta}:function:${statement.value}"]
    }
  }
}

resource "aws_iam_role" "compras_catalogo" {
  name                 = local.nome_compras_catalogo
  assume_role_policy   = data.aws_iam_policy_document.lambda_assume.json
  permissions_boundary = local.teto_dos_servicos
}

resource "aws_iam_role_policy" "compras_catalogo" {
  name   = "chama-o-banco-do-piloto"
  role   = aws_iam_role.compras_catalogo.id
  policy = data.aws_iam_policy_document.compras_catalogo.json
}

resource "aws_cloudwatch_log_group" "compras_catalogo" {
  name              = "/aws/lambda/${local.nome_compras_catalogo}"
  retention_in_days = var.dias_de_log
}

resource "aws_lambda_function" "compras_catalogo" {
  function_name = local.nome_compras_catalogo
  role          = aws_iam_role.compras_catalogo.arn
  runtime       = "python3.13"
  handler       = "contato.lambdas.compras_catalogo.handler"
  architectures = ["arm64"]
  memory_size   = 256
  timeout       = 900 # o máximo de uma Lambda: a função para 90 s antes do fim e a passada seguinte retoma pelo lote em que parou

  filename         = var.pacote_compras_zip
  source_code_hash = filebase64sha256(var.pacote_compras_zip)

  environment {
    variables = {
      CONTATO_INSTANCIA = "compras"
    }
  }

  depends_on = [aws_cloudwatch_log_group.compras_catalogo, aws_iam_role_policy.compras_catalogo]
}

resource "aws_scheduler_schedule" "compras_catalogo" {
  name                         = local.nome_compras_catalogo
  description                  = "Recarrega o catálogo federal (CATMAT e CATSER) depois da troca de sábado 06:00 da fonte. Disparo simulado: aws lambda invoke com {\"op\": \"catalogo.carregar\"} (sem origem, o catalogo.estado mostra manual)"
  schedule_expression          = var.horario_catalogo_federal
  schedule_expression_timezone = "America/Sao_Paulo"
  state                        = var.catalogo_federal_ligado ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.compras_catalogo.arn
    role_arn = aws_iam_role.compras_relogio.arn
    input    = jsonencode({ op = "catalogo.carregar", origem = "relogio" })

    retry_policy {
      maximum_retry_attempts = 0
    }
  }

  depends_on = [aws_iam_role_policy.compras_relogio]
}
