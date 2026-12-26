# O leitor do portal federal de compras (PNCP) do piloto de Contagem (terceiro pacote, 18/12/2026): o plano anual de contratações.
# Desde então a função também lê os pagamentos da prefeitura.
# Entrada: o zip do piloto (o mesmo das outras funções, scripts/aws/montar_pacote_lambda.sh compras) e o nome da função do banco
# do piloto. O que acontece: a função do banco do piloto vive na rede privada e não alcança a internet, e endpoint de VPC e NAT
# são recurso pago e não entram. Por isso esta função fica FORA da rede privada, sem banco e sem segredo: lê o portal e grava
# chamando a carga-mapa-compras-banco, como a cópia noturna (compras_copia.tf). O papel dela só tem InvokeFunction nessa função,
# mais o log. Desde 20/12/2026 (item 0.1.14) as compras dos órgãos NÃO têm mais relógio aqui: a cópia noturna das 23:50
# (compras_copia.tf) traz as compras que a captação já lê do Brasil inteiro, filtradas pelos órgãos da lista do cliente, e a
# operação que as lia aqui saiu do código em 24/12/2026. Três relógios chamam esta função (a entrada de cada um é a mesma do
# disparo simulado, no comentário de cada um):
#   pagamentos todo dia às 05:00, 07:00, 09:00 e 11:00 de Brasília: a primeira rodada que lê tudo vale pelo dia, e as seguintes não pedem nada
#   mensal   dia 1 de cada mês às 04:00: confere se o plano do ano corrente e o do ano seguinte mudaram
#   anual    2 de janeiro às 04:30: lê o plano do ano novo, ninguém precisa lembrar
# Os arquivos e o texto das compras novas não têm relógio aqui desde 20/12/2026 (item 0.1.15): o leitor único da noite, às 00:30
# (compras_leitura_de_imagem.tf), lê tudo isso depois da cópia das compras (23:50) e depois faz a leitura de imagem.
# Os pagamentos (05:00 em diante) e o plano usam a mesma trava do leitor e rodam depois dele.
# Os três relógios usam o papel compras_relogio de compras_funcoes.tf, que ganhou esta função na lista da política (o mesmo
# nome de política, só o Resource mudou).

locals {
  nome_compras_leitor = "${var.prefixo}-compras-leitor"
}

variable "horario_leitor_pagamentos" {
  description = "O relógio diário da leitura dos pagamentos da prefeitura por credor (portal Contas Públicas, que atualiza todo dia), na hora de Brasília. Fica depois das compras (22:30 e 23:15) e do leitor único das 00:30 para as duas leituras não disputarem a trava do leitor. São quatro horas porque o portal cai de madrugada (26/12/2026), e a última fica antes da conferência dos agendados das 12:10. Mudou a última, muda o tenta_ate do relógio."
  type        = string
  default     = "cron(0 5,7,9,11 * * ? *)"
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

variable "leitor_compras_ligado" {
  description = "Liga os relógios dos leitores do portal federal (carga-mapa-compras-leitor)."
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

# A AWS não repete a função do leitor (24/12/2026, itens 0.1.14 e 0.1.18). Na rodada das 05:00 de 24/12/2026 o portal dos pagamentos respondeu
# 500 nos dois meses, e a AWS rodou a mesma leitura mais duas vezes, até as 05:46. O limite vale para a função inteira, e nenhuma rotina dela
# depende da repetição da AWS:
# 1- pagamentos.ler tenta cada mês até 3 vezes, em uns 14 minutos (contato/pagamentos_do_municipio.py). Se o portal continuar fora, o relógio dela
#    chama de novo às 7, às 9 e às 11 horas (26/12/2026). As três quedas de 24 a 26/12 passaram dos 14 minutos, e a de 24/12 acabou entre 05:46 e 06:08.
# 2- plano.rotina repete o pedido ao portal federal que falhou por erro passageiro (carga_mapa/rodada.py), e os relógios dela rodam em 3
#    dias seguidos. O dia seguinte lê o órgão que ficou sem plano conferido no mês, e o PDF das secretarias é lido nos 3 dias.
# 3- plano.ler e plano.secretarias não têm relógio. Quem chama à mão recebe o erro e chama de novo.
# O alarme de erro (alerta.tf) avisa na primeira falha, e nos pagamentos quando a rodada das 11 horas também falha.
resource "aws_lambda_function_event_invoke_config" "compras_leitor_repeticao" {
  function_name          = aws_lambda_function.compras_leitor.function_name
  maximum_retry_attempts = 0
}

# ---------- os relógios (as compras do órgão não têm mais relógio aqui: item 0.1.14, a cópia das 23:50 traz as compras da lista da captação) ----------

resource "aws_scheduler_schedule" "compras_leitor_pagamentos" {
  name                         = "${local.nome_compras_leitor}-pagamentos"
  description                  = "Lê os pagamentos da prefeitura por credor no portal Contas Públicas todo dia, tenta de novo de 2 em 2 horas até as 11 e liga o credor público ao órgão. Disparo simulado: aws lambda invoke com {\"op\": \"pagamentos.ler\"}"
  schedule_expression          = var.horario_leitor_pagamentos
  schedule_expression_timezone = "America/Sao_Paulo"
  state                        = var.leitor_compras_ligado ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.compras_leitor.arn
    role_arn = aws_iam_role.compras_relogio.arn
    input    = jsonencode({ op = "pagamentos.ler", tenta_ate = 11 })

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
