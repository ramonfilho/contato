# O robô de histórico dos contratos (09/12/2026). Entrada: o relógio próprio, de 15 em 15 minutos. O que acontece: a
# mesma imagem do laço, pela entrada handler_historico, lê só a lista de contratos do PNCP, do dia fechado mais novo
# para o mais velho, na janela de 365 dias, e continua do cursor que a rodada anterior guardou no S3
# (estado/pncp_releitura_contratos_0.json, o mesmo arquivo que o laço gravava). Saída: os contratos na tabela
# publicacao, pela Lambda banco, o arquivo bruto e uma linha de log por rodada, com as páginas lidas, os contratos
# gravados e quantos dias faltam. Enquanto este robô está ligado, o laço de 15 minutos fica só com as compras (o
# laco.tf desliga a CARGA_GRAVA_CONTRATOS dele), então os dois nunca leem a mesma página nem gravam o mesmo cursor. A
# função tem 900 s e para de pedir página 90 s antes do fim. Sem histórico a ler, a rodada sai em segundos.

locals {
  nome_historico = "${var.prefixo}-historico-contratos"
  # O robô só anda com a leitura de contratos e a tabela publicacao ligadas. Para desligar, uma PR põe false em
  # var.historico_contratos_ligado: o relógio para, e o laço volta a ler os contratos de cada dia que fecha. Desde
  # 11/12/2026 a variável está em false, porque a carga dos 12 meses fechou em 10/12/2026 às 20:49:40 e o robô rodava
  # vazio de 15 em 15 minutos. A função, o log, o alarme e o cursor no S3 continuam existindo.
  historico_ligado = var.historico_contratos_ligado && var.grava_contratos && var.grava_publicacao
}

resource "aws_cloudwatch_log_group" "historico" {
  name              = "/aws/lambda/${local.nome_historico}"
  retention_in_days = var.dias_de_log
}

resource "aws_lambda_function" "historico" {
  count         = local.com_laco ? 1 : 0
  function_name = local.nome_historico
  role          = aws_iam_role.laco.arn
  package_type  = "Image"
  image_uri     = var.imagem_laco_uri
  architectures = ["arm64"]
  memory_size   = 256
  timeout       = 900

  image_config {
    command = ["carga_mapa.laco.handler_historico"]
  }

  environment {
    variables = {
      CARGA_BALDE        = aws_s3_bucket.dados.bucket
      CARGA_BARRAMENTO   = aws_cloudwatch_event_bus.captacao.name
      CARGA_FUNCAO_BANCO = var.funcao_banco
      # O teto de páginas de contrato por rodada. No laço a variável não é definida, e vale o padrão 10 do código.
      CARGA_PAGINAS_CONTRATOS = tostring(var.paginas_historico_contratos)
      # A mesma chave do laço: desligada, a Lambda banco grava o contrato sem a marca de produto (o contrato potencial).
      CARGA_GRAVA_MARCA = var.grava_marca ? "1" : "0"
    }
  }

  depends_on = [aws_cloudwatch_log_group.historico, aws_iam_role_policy.laco]
}

resource "aws_scheduler_schedule" "historico" {
  count               = local.com_laco ? 1 : 0
  name                = local.nome_historico
  description         = "Chama o robo de historico dos contratos de 15 em 15 minutos"
  schedule_expression = "rate(15 minutes)"
  state               = local.historico_ligado ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.historico[0].arn
    role_arn = aws_iam_role.relogio[0].arn

    retry_policy {
      maximum_retry_attempts = 0
    }
  }

  depends_on = [aws_iam_role_policy.relogio]
}

# ---------- o alarme: 2 horas seguidas com 3 rodadas com erro ou mais ----------
# O robô roda de 15 em 15 minutos, 4 vezes por hora. A queda isolada do Portal não liga o alarme: em 10/12/2026 o
# Portal deu timeout e 503 das 04:08 às 04:49, o que derruba no máximo 3 rodadas, todas na mesma hora ou divididas
# entre duas horas, e a rodada seguinte continua do cursor. O alarme liga quando duas horas seguidas tiveram, cada
# uma, 3 rodadas com erro ou mais, que é perto de 1 hora e meia de falha. Ligado, manda e-mail pelo tópico do alerta.

resource "aws_cloudwatch_metric_alarm" "historico_com_erro" {
  count               = local.com_laco ? 1 : 0
  alarm_name          = "${local.nome_historico}-com-erro"
  alarm_description   = "O robo de historico dos contratos terminou com erro em 3 rodadas ou mais por hora, em 2 horas seguidas"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 2
  datapoints_to_alarm = 2
  threshold           = 3
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerta.arn]

  dimensions = {
    FunctionName = aws_lambda_function.historico[0].function_name
  }
}
