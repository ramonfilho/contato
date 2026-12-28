# A conferência diária dos programas agendados (Decisão 231 do Ramon, 24/12/2026, 12:17:47: "Se tiver funcionalidade que seja melhorada por ter
# mais agendadores, não tem problema.").
# Para que serve: o programa que deixa de rodar não gera erro nenhum, e os alarmes de programa_que_nao_rodou.tf cobrem só dez. Esta função confere
# todos, uma vez por dia, e manda um e-mail só, com a lista dos que não rodaram e dos que rodaram e falharam. Sem nada a avisar, nada sai.
# Entrada: o relógio das 12:10 e a lista dos programas agendados. A lista sai desta mesma pasta e dos fluxos do Airflow, na montagem do pacote
# (scripts/aws/lista_dos_agendados.py), então o relógio novo entra na conferência sozinho.
# O que acontece: para cada programa, contato/lambdas/confere_agendados.py lê as últimas rodadas no registro de rodada (banco da captação,
# consulta.ler), ou na métrica da AWS quando ele não grava rodada, e compara com a hora em que ele devia ter rodado (contato/agendados.py).
# Saída: um e-mail pelo tópico do alerta (alerta.tf) e uma linha de log por conferência. Nada é gravado em banco nenhum.
# Por que 12:10: é a primeira hora em que tudo da madrugada e da manhã já acabou. A última chamada da manhã é a da reserva das 11:40, que pode
# durar 15 minutos, e a carga das 06:00 tem até as 12:00 pelo tempo máximo dela. No dia 16 a parte do TSE da carga mensal pode ir até as 13:00, e
# a que ainda estiver rodando às 12:10 é julgada no dia seguinte. A chamada das 14:00 do catálogo, no domingo, é vista na segunda. A das 14:00 de
# sábado não é vista, porque no domingo às 12:10 já vale a das 08:00 de domingo.
# A permissão é só de leitura e de envio ao tópico. O IAM não separa as operações da função do banco da captação: o código desta recusa todas
# menos a consulta.ler, que roda numa transação só de leitura.
# Custo: os dois alarmes daqui, US$ 0,20 por mês. A função roda uns 30 s por dia e fica na faixa gratuita, e as métricas lidas custam menos de
# US$ 0,01 por mês (US$ 0,01 a cada mil métricas pedidas).

locals {
  nome_confere_agendados = "${var.prefixo}-confere-agendados"

  # O único relógio que nasceu fora do Terraform (10/11/2026, pela linha de comando). Ele está aqui só para entrar na lista da conferência: este
  # local não cria nem muda nada na nuvem.
  relogios_de_fora_do_terraform = {
    contato-venda-batimento = {
      descricao = "Chama a rodada vazia da captação uma vez por dia"
      horario   = "cron(50 6 * * ? *)"
      fuso      = "America/Sao_Paulo"
      funcao    = var.funcao_banco
      evento    = { op = "batimento" }
    }
  }
}

variable "horario_confere_agendados" {
  description = "O horário da conferência diária dos programas agendados, na hora de Brasília. Ele fica depois da última rotina da manhã: tests/test_confere_agendados.py reprova o horário em que alguma rotina do dia ainda pode estar rodando."
  type        = string
  default     = "cron(10 12 * * ? *)"
}

data "aws_iam_policy_document" "confere_agendados" {
  statement {
    sid       = "Log"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.confere_agendados.arn}:*"]
  }

  statement {
    sid       = "LeORegistroDeRodada"
    actions   = ["lambda:InvokeFunction"]
    resources = [local.arn_da_funcao_banco]
  }

  # Uma vez por dia: a limpeza do registro de acesso e o aviso de que as contas de um teste podem sair (contato/dados_do_teste.py).
  statement {
    sid       = "PedeOTrabalhoDoDiaAoBancoDoPiloto"
    actions   = ["lambda:InvokeFunction"]
    resources = ["arn:aws:lambda:${var.regiao}:${local.conta}:function:${local.nome_compras_banco}"]
  }

  # Estas três leituras não aceitam recurso mais estreito que "*" (referência de ações da AWS, lida em 24/12/2026).
  statement {
    sid       = "LeAsMetricasOsRelogiosEOsFluxos"
    actions   = ["cloudwatch:GetMetricData", "scheduler:ListSchedules", "airflow-serverless:ListWorkflows"]
    resources = ["*"]
  }

  statement {
    sid       = "LeAsRodadasDosFluxos"
    actions   = ["airflow-serverless:ListWorkflowRuns"]
    resources = ["arn:aws:airflow-serverless:${var.regiao}:${local.conta}:workflow/${var.prefixo}-*"]
  }

  # Sem decifrar: esta função não tem permissão na chave do cofre, e só o dia da troca interessa.
  statement {
    sid       = "LeODiaDaTrocaDaChaveDoModelo"
    actions   = ["ssm:GetParameter"]
    resources = local.chave_e_credito
  }

  # O nome do aviso já mandado fica no grupo do redator, para as duas funções não mandarem o mesmo (contato/gasto_da_chave.py).
  statement {
    sid       = "MarcaOAvisoDoCredito"
    actions   = ["logs:CreateLogStream"]
    resources = ["${aws_cloudwatch_log_group.compras_redator.arn}:*"]
  }

  statement {
    sid       = "MandaOEmail"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.alerta.arn]
  }
}

resource "aws_iam_role" "confere_agendados" {
  name                 = local.nome_confere_agendados
  assume_role_policy   = data.aws_iam_policy_document.lambda_assume.json
  permissions_boundary = local.teto_dos_servicos
}

resource "aws_iam_role_policy" "confere_agendados" {
  name   = "le-as-rodadas-e-manda-o-email"
  role   = aws_iam_role.confere_agendados.id
  policy = data.aws_iam_policy_document.confere_agendados.json
}

resource "aws_cloudwatch_log_group" "confere_agendados" {
  name              = "/aws/lambda/${local.nome_confere_agendados}"
  retention_in_days = var.dias_de_log
}

resource "aws_lambda_function" "confere_agendados" {
  function_name = local.nome_confere_agendados
  role          = aws_iam_role.confere_agendados.arn
  runtime       = "python3.13"
  handler       = "contato.lambdas.confere_agendados.handler"
  architectures = ["arm64"]
  memory_size   = 512
  timeout       = 300

  filename         = var.pacote_compras_zip
  source_code_hash = filebase64sha256(var.pacote_compras_zip)

  environment {
    variables = {
      CONTATO_INSTANCIA                 = "compras"
      CONTATO_TOPICO_DO_ALERTA          = aws_sns_topic.alerta.arn
      CONTATO_FUNCAO_DO_BANCO_DO_PILOTO = local.nome_compras_banco
      # o nome do parâmetro da chave da Anthropic, nunca o valor: a função só lê o dia em que ele foi trocado (contato/gasto_da_chave.py)
      CONTATO_PARAMETRO_DA_CHAVE_DO_MODELO = local.chave_do_redator
      CONTATO_GRUPO_DOS_AVISOS             = aws_cloudwatch_log_group.compras_redator.name
    }
  }

  depends_on = [aws_cloudwatch_log_group.confere_agendados, aws_iam_role_policy.confere_agendados]
}

# Sem repetição da AWS: a conferência que falha depois de mandar o e-mail mandaria o mesmo e-mail de novo.
resource "aws_lambda_function_event_invoke_config" "confere_agendados" {
  function_name          = aws_lambda_function.confere_agendados.function_name
  maximum_retry_attempts = 0
}

# ---------- o relógio ----------

resource "aws_iam_role_policy" "compras_relogio_confere_agendados" {
  name = "chama-a-conferencia-dos-agendados"
  role = aws_iam_role.compras_relogio.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "lambda:InvokeFunction"
      Resource = aws_lambda_function.confere_agendados.arn
    }]
  })
}

resource "aws_scheduler_schedule" "confere_agendados" {
  name                         = local.nome_confere_agendados
  description                  = "Confere uma vez por dia se todos os programas agendados rodaram e manda um e-mail com os que não rodaram. Disparo simulado: aws lambda invoke com {}, ou com {\"agora\": \"2026-12-26T12:10:00-03:00\"} para simular outro dia"
  schedule_expression          = var.horario_confere_agendados
  schedule_expression_timezone = "America/Sao_Paulo"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.confere_agendados.arn
    role_arn = aws_iam_role.compras_relogio.arn
    input    = "{}"

    retry_policy {
      maximum_retry_attempts = 0
    }
  }

  depends_on = [aws_iam_role_policy.compras_relogio_confere_agendados]
}

# ---------- quem confere a conferência ----------
# Os dois alarmes são do tipo que a pasta já usa: o de erro (alerta.tf) e o do programa que não rodou (programa_que_nao_rodou.tf). O segundo olha
# 26 horas, o intervalo de um dia mais 2 horas de folga. Na publicação ele liga uma vez e manda 1 e-mail, porque a métrica nasce vazia, e volta ao
# normal depois da primeira rodada.

resource "aws_cloudwatch_metric_alarm" "confere_agendados_com_erro" {
  alarm_name          = "${local.nome_confere_agendados}-com-erro"
  alarm_description   = "A conferencia diaria dos programas agendados terminou com erro"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerta.arn]

  dimensions = {
    FunctionName = aws_lambda_function.confere_agendados.function_name
  }
}

resource "aws_cloudwatch_metric_alarm" "confere_agendados_nao_rodou" {
  alarm_name          = "${local.nome_confere_agendados}-nao-rodou"
  alarm_description   = "A conferencia diaria dos programas agendados nao teve nenhuma rodada nas ultimas 26 horas"
  namespace           = "AWS/Lambda"
  metric_name         = "Invocations"
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 26
  datapoints_to_alarm = 26
  threshold           = 1
  comparison_operator = "LessThanThreshold"
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.alerta.arn]

  dimensions = {
    FunctionName = aws_lambda_function.confere_agendados.function_name
  }
}
