# O leitor de pregão, concorrência e inexigibilidade (09/12/2026). Entrada: o relógio próprio, uma rodada por hora. O
# que acontece: a mesma imagem do laço, pela entrada carga_mapa.laco.handler_outras_modalidades, lê no Portal Nacional
# os avisos de pregão eletrônico (6), pregão presencial (7), concorrência eletrônica (4), concorrência presencial (5)
# e inexigibilidade (9), mais o credenciamento (12) e o concurso (3) desde 20/12/2026 (item 0.1.16), que o laço de 15
# minutos não lê, porque ele fica só com a dispensa (8). Saída: o arquivo bruto
# no S3 e a linha na tabela publicacao, pela Lambda banco, com a busca dos produtos do catálogo. Nada vira o evento
# compra.aberta. Cada modalidade tem o cursor dela no S3 (estado/pncp_publicacao_<modalidade>
# e estado/pncp_releitura_publicacao_<modalidade>) e a linha dela no registro de leitura (compra/<modalidade>), então
# este leitor não disputa cursor com o laço, com a reserva nem com o robô de histórico. A rodada para no teto de
# pedidos ao Portal ou aos 780 s, e a rodada seguinte continua de onde esta parou.

locals {
  nome_outras_modalidades = "${var.prefixo}-leitor-pregao-concorrencia-inexigibilidade"
  # O leitor grava pela Lambda banco na tabela publicacao, então só anda com ela ligada. Para desligar, uma PR põe
  # false em var.leitor_pregao_concorrencia_inexigibilidade_ligado: o relógio para, e a função continua.
  outras_modalidades_ligado = var.leitor_pregao_concorrencia_inexigibilidade_ligado && var.grava_publicacao
}

resource "aws_cloudwatch_log_group" "outras_modalidades" {
  name              = "/aws/lambda/${local.nome_outras_modalidades}"
  retention_in_days = var.dias_de_log
}

resource "aws_lambda_function" "outras_modalidades" {
  count         = local.com_laco ? 1 : 0
  function_name = local.nome_outras_modalidades
  role          = aws_iam_role.laco.arn
  package_type  = "Image"
  image_uri     = var.imagem_laco_uri
  architectures = ["arm64"]
  memory_size   = 256
  timeout       = 900

  image_config {
    command = ["carga_mapa.laco.handler_outras_modalidades"]
  }

  environment {
    variables = {
      CARGA_BALDE        = aws_s3_bucket.dados.bucket
      CARGA_BARRAMENTO   = aws_cloudwatch_event_bus.captacao.name
      CARGA_FUNCAO_BANCO = var.funcao_banco
      CARGA_MODALIDADES  = var.modalidades_pregao_concorrencia_inexigibilidade
      # O teto de pedidos ao Portal por rodada, somadas as sete modalidades e contadas as tentativas repetidas.
      CARGA_PEDIDOS_RODADA = tostring(var.pedidos_pregao_concorrencia_inexigibilidade)
      # A mesma chave da marca de produto do laço: ligada, o aviso passa pela busca dos produtos do catálogo.
      CARGA_GRAVA_MARCA = var.grava_marca ? "1" : "0"
      # O intervalo do relógio para a vez do Portal (vez.py). Só vai quando o relógio é o de 1 hora, porque com outro
      # horário o número estaria errado, e sem ele o leitor lento só não pede enquanto esta rodada está lendo.
      CARGA_INTERVALO_S = var.horario_pregao_concorrencia_inexigibilidade == "rate(1 hour)" ? "3600" : ""
    }
  }

  depends_on = [aws_cloudwatch_log_group.outras_modalidades, aws_iam_role_policy.laco]
}

resource "aws_scheduler_schedule" "outras_modalidades" {
  count               = local.com_laco ? 1 : 0
  name                = local.nome_outras_modalidades
  description         = "Chama o leitor de pregao, concorrencia e inexigibilidade uma vez por hora"
  schedule_expression = var.horario_pregao_concorrencia_inexigibilidade
  state               = local.outras_modalidades_ligado ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.outras_modalidades[0].arn
    role_arn = aws_iam_role.relogio[0].arn

    retry_policy {
      maximum_retry_attempts = 0
    }
  }

  depends_on = [aws_iam_role_policy.relogio]
}

# O alarme próprio: a rodada é de hora em hora, então ele olha as últimas 3 horas e dispara quando 2 delas terminaram
# com erro. Uma queda isolada do Portal não dispara, porque a rodada seguinte continua do cursor.
resource "aws_cloudwatch_metric_alarm" "outras_modalidades_com_erro" {
  count               = local.com_laco ? 1 : 0
  alarm_name          = "${local.nome_outras_modalidades}-com-erro"
  alarm_description   = "O leitor de pregao, concorrencia e inexigibilidade terminou com erro em 2 das ultimas 3 horas"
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
    FunctionName = aws_lambda_function.outras_modalidades[0].function_name
  }
}
