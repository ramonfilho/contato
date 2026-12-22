# O leitor lento dos contratos antigos (14/12/2026). Entrada: o relógio próprio, uma rodada por hora. O que acontece: a
# mesma imagem do laço, pela entrada carga_mapa.leitor_lento.handler, lê a lista de contratos do PNCP de 01/01/2022 até
# a véspera da janela de 365 dias do leitor de 15 minutos, um dia por vez, do mais velho para o mais novo, e guarda o
# ponto de parada no S3 (estado/pncp_leitor_lento_contratos.json). Antes de cada pedido ele confere a vez do Portal
# (estado/portal_em_uso/, que o leitor de 15 minutos e o de hora em hora gravam) e o histórico de execução da leitura
# diária das assinaturas, e não pede com nenhum deles lendo. Na primeira recusa do Portal (403, 429 ou página no lugar
# da resposta) a rodada para, e a seguinte continua de onde esta parou. Saída: os contratos na tabela publicacao, pela
# Lambda banco, o arquivo bruto e uma linha de log por rodada, com os dias lidos, os dias que faltam, as recusas e os
# contratos gravados. Quando o período termina a função para de pedir sozinha, e a rodada sai em milissegundos.

locals {
  nome_leitor_lento = "${var.prefixo}-leitor-lento-contratos"
  # O leitor grava pela Lambda banco na tabela publicacao, então só anda com a leitura de contratos e a tabela
  # ligadas. Para desligar, uma PR põe false em var.leitor_lento_contratos_ligado: o relógio para, a função recusa a
  # rodada chamada à mão, e a função, o log e o ponto de parada no S3 continuam existindo.
  leitor_lento_ligado = var.leitor_lento_contratos_ligado && var.grava_contratos && var.grava_publicacao
}

resource "aws_cloudwatch_log_group" "leitor_lento" {
  name              = "/aws/lambda/${local.nome_leitor_lento}"
  retention_in_days = var.dias_de_log
}

resource "aws_lambda_function" "leitor_lento" {
  count         = local.com_laco ? 1 : 0
  function_name = local.nome_leitor_lento
  role          = aws_iam_role.laco.arn
  package_type  = "Image"
  image_uri     = var.imagem_laco_uri
  architectures = ["arm64"]
  memory_size   = 256
  timeout       = 900

  image_config {
    command = ["carga_mapa.leitor_lento.handler"]
  }

  environment {
    variables = {
      CARGA_BALDE        = aws_s3_bucket.dados.bucket
      CARGA_BARRAMENTO   = aws_cloudwatch_event_bus.captacao.name
      CARGA_FUNCAO_BANCO = var.funcao_banco
      # A chave: com 0 a função não pede nada ao Portal, nem chamada à mão.
      CARGA_LEITOR_LENTO = local.leitor_lento_ligado ? "1" : "0"
      # O teto de páginas de 500 contratos por rodada.
      CARGA_LENTO_PAGINAS = tostring(var.paginas_leitor_lento_contratos)
      # As horas de Brasília em que o leitor não pede: o fluxo diário, a reserva e a conferência de prorrogação.
      CARGA_LENTO_HORAS_PARADAS = var.horas_paradas_leitor_lento_contratos
      # O intervalo do relógio, que vai escrito no registro da vez do próprio leitor lento (vez.py).
      CARGA_INTERVALO_S = var.horario_leitor_lento_contratos == "rate(1 hour)" ? "3600" : ""
      # A mesma chave do laço: ligada, o contrato antigo passa pela busca dos produtos do catálogo (o contrato potencial).
      CARGA_GRAVA_MARCA = var.grava_marca ? "1" : "0"
    }
  }

  depends_on = [aws_cloudwatch_log_group.leitor_lento, aws_iam_role_policy.laco]
}

resource "aws_scheduler_schedule" "leitor_lento" {
  count               = local.com_laco ? 1 : 0
  name                = local.nome_leitor_lento
  description         = "Chama o leitor lento dos contratos antigos uma vez por hora"
  schedule_expression = var.horario_leitor_lento_contratos
  state               = local.leitor_lento_ligado ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.leitor_lento[0].arn
    role_arn = aws_iam_role.relogio[0].arn

    retry_policy {
      maximum_retry_attempts = 0
    }
  }

  depends_on = [aws_iam_role_policy.relogio]
}

# O alarme do leitor lento (22/12/2026, Decisão 80 do chat do Escritório, registro 1179: alarme em todo programa
# agendado). Entrada: a métrica Errors que a Lambda publica de graça. O que acontece: o leitor roda de hora em hora e
# para na primeira recusa do Portal, e a queda do Portal de 14 e 15/12 durou uns 40 minutos. Por isso o alarme liga
# com 2 das últimas 3 rodadas com erro, e uma queda isolada do Portal não manda e-mail. Saída: e-mail pelo tópico do
# alerta (alerta.tf).

resource "aws_cloudwatch_metric_alarm" "leitor_lento_com_erro" {
  count               = local.com_laco ? 1 : 0
  alarm_name          = "${local.nome_leitor_lento}-com-erro"
  alarm_description   = "O leitor lento dos contratos antigos terminou com erro em 2 das ultimas 3 rodadas de hora em hora"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 3
  datapoints_to_alarm = 2
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerta.arn]

  dimensions = {
    FunctionName = aws_lambda_function.leitor_lento[0].function_name
  }
}
