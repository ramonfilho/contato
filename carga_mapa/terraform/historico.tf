# O robô de histórico dos contratos (09/12/2026), sem relógio desde 23/12/2026. Entrada: uma chamada à mão. O que
# acontece: a mesma imagem do laço, pela entrada handler_historico, lê só a lista de contratos do PNCP, do dia fechado
# mais novo para o mais velho, na janela de 365 dias, e continua do cursor que a rodada anterior guardou no S3
# (estado/pncp_releitura_contratos_0.json, o mesmo arquivo que o laço grava). Saída: os contratos na tabela publicacao,
# pela Lambda banco, o arquivo bruto e uma linha de log por rodada, com as páginas lidas, os contratos gravados e
# quantos dias faltam. A função tem 900 s e para de pedir página 90 s antes do fim.
#
# A carga dos 12 meses fechou em 10/12/2026 às 20:49:40, e o relógio de 15 em 15 minutos ficou parado de 11/12 até sair
# do Terraform em 23/12/2026 (apagamentos_declarados.toml). A variável que o ligava saiu junto: ela também tirava a
# leitura de contratos do laço, e ligada sem o relógio deixaria os contratos sem leitor nenhum. A função, o log, o
# alarme e o cursor no S3 continuam existindo. O laço usa o mesmo cursor, então a chamada à mão espera o laço parar.

locals {
  nome_historico = "${var.prefixo}-historico-contratos"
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

# ---------- o alarme: 2 horas seguidas com 3 rodadas com erro ou mais ----------
# A régua é da época do relógio, quando o robô rodava 4 vezes por hora. A queda isolada do Portal não liga o alarme: em 10/12/2026 o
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
