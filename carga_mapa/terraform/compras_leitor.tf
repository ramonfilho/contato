# Os leitores do portal federal de compras (PNCP) do piloto de Contagem (terceiro pacote, 18/12/2026): as compras do órgão
# desde 1º de janeiro e o plano anual de contratações.
# Entrada: o zip do piloto (o mesmo das outras funções, scripts/aws/montar_pacote_lambda.sh compras) e o nome da função do banco
# do piloto. O que acontece: a função do banco do piloto vive na rede privada e não alcança a internet, e endpoint de VPC e NAT
# são recurso pago e não entram. Por isso esta função fica FORA da rede privada, sem banco e sem segredo: lê o portal e grava
# chamando a carga-mapa-compras-banco, como a cópia noturna (compras_copia.tf). O papel dela só tem InvokeFunction nessa função,
# mais o log. Três relógios chamam esta função (a entrada de cada um é a mesma do disparo simulado, no comentário de cada um):
#   compras  todo dia às 03:30 de Brasília (depois da cópia dos contratos, às 03:00)
#   mensal   dia 1 de cada mês às 04:00: confere se o plano do ano corrente e o do ano seguinte mudaram
#   anual    2 de janeiro às 04:30: lê o plano do ano novo, ninguém precisa lembrar
#   documentos todo dia às 05:30 (19/12/2026): os arquivos e o texto das compras novas, depois das compras (03:30 e 04:15) e dos
#            pagamentos (05:00), que usam a mesma trava do leitor. O que fica de fora (escaneado, grande, fonte quebrada) vai à
#            fila da leitura de imagem (compras_leitura_de_imagem.tf)
# Os três relógios usam o papel compras_relogio de compras_funcoes.tf, que ganhou esta função na lista da política (o mesmo
# nome de política, só o Resource mudou).

locals {
  nome_compras_leitor = "${var.prefixo}-compras-leitor"
}

variable "horario_leitor_compras" {
  description = "O relógio diário da leitura das compras do órgão no portal federal, na hora de Brasília."
  type        = string
  default     = "cron(30 3 * * ? *)"
}

variable "horario_leitor_compras_continuacao" {
  description = "A segunda passada diária da leitura das compras, 45 minutos depois da primeira: a leitura do município inteiro (todas as modalidades, em janelas de um ano) pode não caber nos 900 s de uma chamada, e quem já terminou no dia só confere e sai."
  type        = string
  default     = "cron(15 4 * * ? *)"
}

variable "horario_leitor_pagamentos" {
  description = "O relógio diário da leitura dos pagamentos da prefeitura por credor (portal Contas Públicas, que atualiza todo dia), na hora de Brasília. Fica depois das compras (03:30 e 04:15) para as duas leituras não disputarem a trava do leitor."
  type        = string
  default     = "cron(0 5 * * ? *)"
}

variable "horario_leitor_plano_mensal" {
  description = "O relógio mensal da conferência do plano anual, na hora de Brasília, nos dias 1 a 3: o que não coube numa rodada é lido na seguinte, sem disparo à mão."
  type        = string
  default     = "cron(0 4 1-3 * ? *)"
}

variable "horario_leitor_plano_anual" {
  description = "O relógio anual da leitura do plano do ano novo, na hora de Brasília, de 2 a 4 de janeiro: o que não coube numa rodada é lido na seguinte, sem disparo à mão."
  type        = string
  default     = "cron(30 4 2-4 1 ? *)"
}

variable "horario_leitor_documentos" {
  description = "O relógio diário da leitura dos arquivos e do texto das compras novas (op compras.documentos), na hora de Brasília. Fica depois dos pagamentos (05:00), porque as leituras dividem a trava do leitor e a segunda chamada ao mesmo tempo é recusada. A compra que não coube nos 900 s fica para o dia seguinte, e repetir não duplica (o banco só devolve o que falta)."
  type        = string
  default     = "cron(30 5 * * ? *)"
}

variable "leitor_compras_ligado" {
  description = "Liga os três relógios dos leitores do portal federal (carga-mapa-compras-leitor)."
  type        = bool
  default     = true
}

data "aws_iam_policy_document" "compras_leitor" {
  statement {
    sid       = "Log"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.compras_leitor.arn}:*"]
  }

  statement {
    sid       = "ChamaOBancoDoPiloto"
    actions   = ["lambda:InvokeFunction"]
    resources = ["arn:aws:lambda:${var.regiao}:${local.conta}:function:${local.nome_compras_banco}"]
  }
}

resource "aws_iam_role" "compras_leitor" {
  name                 = local.nome_compras_leitor
  assume_role_policy   = data.aws_iam_policy_document.lambda_assume.json
  permissions_boundary = local.teto_dos_servicos
}

resource "aws_iam_role_policy" "compras_leitor" {
  name   = "chama-o-banco-do-piloto"
  role   = aws_iam_role.compras_leitor.id
  policy = data.aws_iam_policy_document.compras_leitor.json
}

resource "aws_cloudwatch_log_group" "compras_leitor" {
  name              = "/aws/lambda/${local.nome_compras_leitor}"
  retention_in_days = var.dias_de_log
}

resource "aws_lambda_function" "compras_leitor" {
  function_name = local.nome_compras_leitor
  role          = aws_iam_role.compras_leitor.arn
  runtime       = "python3.13"
  handler       = "contato.lambdas.compras_leitor.handler"
  architectures = ["arm64"]
  memory_size   = 256
  timeout       = 900 # o máximo de uma Lambda: a função para antes de abrir uma página que não caiba, e a chamada seguinte continua

  filename         = var.pacote_compras_zip
  source_code_hash = filebase64sha256(var.pacote_compras_zip)

  environment {
    variables = {
      CONTATO_INSTANCIA = "compras"
    }
  }

  depends_on = [aws_cloudwatch_log_group.compras_leitor, aws_iam_role_policy.compras_leitor]
}

# ---------- os relógios (o das compras tem duas passadas por dia) ----------

resource "aws_scheduler_schedule" "compras_leitor_compras" {
  name                         = "${local.nome_compras_leitor}-compras"
  description                  = "Lê as compras do órgão no portal federal todo dia. Disparo simulado: aws lambda invoke com {\"op\": \"compras.ler\"}"
  schedule_expression          = var.horario_leitor_compras
  schedule_expression_timezone = "America/Sao_Paulo"
  state                        = var.leitor_compras_ligado ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.compras_leitor.arn
    role_arn = aws_iam_role.compras_relogio.arn
    input    = jsonencode({ op = "compras.ler" })

    retry_policy {
      maximum_retry_attempts = 0
    }
  }

  depends_on = [aws_iam_role_policy.compras_relogio]
}

resource "aws_scheduler_schedule" "compras_leitor_compras_continuacao" {
  name                         = "${local.nome_compras_leitor}-compras-continuacao"
  description                  = "Segunda passada diária da leitura das compras (retoma de onde a primeira parou, e não faz nada se ela terminou). Disparo simulado: aws lambda invoke com {\"op\": \"compras.ler\"}"
  schedule_expression          = var.horario_leitor_compras_continuacao
  schedule_expression_timezone = "America/Sao_Paulo"
  state                        = var.leitor_compras_ligado ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.compras_leitor.arn
    role_arn = aws_iam_role.compras_relogio.arn
    input    = jsonencode({ op = "compras.ler" })

    retry_policy {
      maximum_retry_attempts = 0
    }
  }

  depends_on = [aws_iam_role_policy.compras_relogio]
}

resource "aws_scheduler_schedule" "compras_leitor_pagamentos" {
  name                         = "${local.nome_compras_leitor}-pagamentos"
  description                  = "Lê os pagamentos da prefeitura por credor no portal Contas Públicas todo dia e liga o credor público ao órgão. Disparo simulado: aws lambda invoke com {\"op\": \"pagamentos.ler\"}"
  schedule_expression          = var.horario_leitor_pagamentos
  schedule_expression_timezone = "America/Sao_Paulo"
  state                        = var.leitor_compras_ligado ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.compras_leitor.arn
    role_arn = aws_iam_role.compras_relogio.arn
    input    = jsonencode({ op = "pagamentos.ler" })

    retry_policy {
      maximum_retry_attempts = 0
    }
  }

  depends_on = [aws_iam_role_policy.compras_relogio]
}

resource "aws_scheduler_schedule" "compras_leitor_plano_mensal" {
  name                         = "${local.nome_compras_leitor}-plano-mensal"
  description                  = "Confere todo mês o plano anual do ano corrente e do seguinte. Disparo simulado: {\"op\": \"plano.rotina\", \"modo\": \"mensal\"}"
  schedule_expression          = var.horario_leitor_plano_mensal
  schedule_expression_timezone = "America/Sao_Paulo"
  state                        = var.leitor_compras_ligado ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.compras_leitor.arn
    role_arn = aws_iam_role.compras_relogio.arn
    input    = jsonencode({ op = "plano.rotina", modo = "mensal" })

    retry_policy {
      maximum_retry_attempts = 0
    }
  }

  depends_on = [aws_iam_role_policy.compras_relogio]
}

resource "aws_scheduler_schedule" "compras_leitor_plano_anual" {
  name                         = "${local.nome_compras_leitor}-plano-anual"
  description                  = "Lê em 2 de janeiro o plano anual do ano novo. Disparo simulado: {\"op\": \"plano.rotina\", \"modo\": \"anual\"}"
  schedule_expression          = var.horario_leitor_plano_anual
  schedule_expression_timezone = "America/Sao_Paulo"
  state                        = var.leitor_compras_ligado ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.compras_leitor.arn
    role_arn = aws_iam_role.compras_relogio.arn
    input    = jsonencode({ op = "plano.rotina", modo = "anual" })

    retry_policy {
      maximum_retry_attempts = 0
    }
  }

  depends_on = [aws_iam_role_policy.compras_relogio]
}

resource "aws_scheduler_schedule" "compras_leitor_documentos" {
  name                         = "${local.nome_compras_leitor}-documentos"
  description                  = "Lê os arquivos e o texto das compras novas todo dia, depois das compras e dos pagamentos. Disparo simulado: aws lambda invoke com {\"op\": \"compras.documentos\"}"
  schedule_expression          = var.horario_leitor_documentos
  schedule_expression_timezone = "America/Sao_Paulo"
  state                        = var.leitor_compras_ligado ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.compras_leitor.arn
    role_arn = aws_iam_role.compras_relogio.arn
    input    = jsonencode({ op = "compras.documentos" })

    retry_policy {
      maximum_retry_attempts = 0
    }
  }

  depends_on = [aws_iam_role_policy.compras_relogio]
}
