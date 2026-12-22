# O laço do PNCP. Entrada: o relógio (EventBridge Scheduler) a cada var.intervalo_pncp_minutos. O que acontece: a
# função Lambda lê o fim da lista do dia no PNCP, guarda o bruto no S3, publica compra.aberta no barramento e manda
# cada compra lida para a Lambda banco do contato (var.funcao_banco), que grava na tabela publicacao do RDS (até
# 10/12/2026 gravava também na tabela antiga compra, apagada pela migração 0011). Saída: o evento, o arquivo bruto, a linha no banco e uma linha de log por rodada. A função fica fora da VPC,
# porque precisa da internet e a VPC padrão não tem NAT (que custaria uns US$ 36 por mês), e por isso chama a Lambda
# banco, que fica dentro da VPC, em vez de abrir o RDS. Estes recursos só nascem com a imagem no ECR.

data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "laco" {
  statement {
    sid     = "Log"
    actions = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = [
      "${aws_cloudwatch_log_group.laco.arn}:*", "${aws_cloudwatch_log_group.reserva.arn}:*",
      "${aws_cloudwatch_log_group.historico.arn}:*", "${aws_cloudwatch_log_group.prorrogacao.arn}:*",
      "${aws_cloudwatch_log_group.outras_modalidades.arn}:*",
      # O leitor lento usa este papel desde 14/12/2026. Sem esta linha a primeira rodada dele gravou os contratos e não
      # deixou nenhuma linha de log, porque a função não podia criar o fluxo no próprio grupo.
      "${aws_cloudwatch_log_group.leitor_lento.arn}:*",
    ]
  }

  statement {
    sid       = "BrutoECursor"
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${aws_s3_bucket.dados.arn}/bruto/pncp/*", "${aws_s3_bucket.dados.arn}/estado/*"]
  }

  # Sem a listagem, o S3 responde 403 em vez de NoSuchKey para o cursor que ainda não existe.
  statement {
    sid       = "Listar"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.dados.arn]
  }

  statement {
    sid       = "Evento"
    actions   = ["events:PutEvents"]
    resources = [aws_cloudwatch_event_bus.captacao.arn]
  }

  # O e-mail das dúvidas da classificação (duvidas.tf): a função da conferência usa este papel e publica só nesse tópico.
  statement {
    sid       = "EmailDasDuvidas"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.duvidas.arn]
  }

  # A chave da conta de serviço do Google da planilha das dúvidas (duvidas.tf, 14/12/2026): só a leitura deste
  # parâmetro cifrado, que a rodada das dúvidas faz em tempo de execução. O valor é gravado fora do Terraform.
  statement {
    sid       = "LeAChaveDaPlanilhaDasDuvidas"
    actions   = ["ssm:GetParameter"]
    resources = ["arn:aws:ssm:${var.regiao}:${local.conta}:parameter${var.parametro_da_planilha_das_duvidas}"]
  }

  # A gravação da compra: só a chamada à Lambda banco do contato, que tem a lista fechada de operações no RDS.
  dynamic "statement" {
    for_each = var.funcao_banco == "" ? [] : [var.funcao_banco]
    content {
      sid       = "GravaCompra"
      actions   = ["lambda:InvokeFunction"]
      resources = ["arn:aws:lambda:${var.regiao}:${local.conta}:function:${statement.value}"]
    }
  }
}

resource "aws_iam_role" "laco" {
  name                 = local.nome_laco
  assume_role_policy   = data.aws_iam_policy_document.lambda_assume.json
  permissions_boundary = local.teto_dos_servicos
}

resource "aws_iam_role_policy" "laco" {
  name   = "laco"
  role   = aws_iam_role.laco.id
  policy = data.aws_iam_policy_document.laco.json
}

resource "aws_cloudwatch_log_group" "laco" {
  name              = "/aws/lambda/${local.nome_laco}"
  retention_in_days = var.dias_de_log
}

resource "aws_cloudwatch_log_group" "reserva" {
  name              = "/aws/lambda/${local.nome_reserva}"
  retention_in_days = var.dias_de_log
}

resource "aws_lambda_function" "laco" {
  count         = local.com_laco ? 1 : 0
  function_name = local.nome_laco
  role          = aws_iam_role.laco.arn
  package_type  = "Image"
  image_uri     = var.imagem_laco_uri
  architectures = ["arm64"]
  memory_size   = 256
  timeout       = local.limite_laco_s

  image_config {
    command = ["carga_mapa.laco.handler"]
  }

  environment {
    variables = {
      CARGA_BALDE       = aws_s3_bucket.dados.bucket
      CARGA_BARRAMENTO  = aws_cloudwatch_event_bus.captacao.name
      CARGA_MODALIDADES = var.modalidades_pncp
      CARGA_ROTA        = var.rota_pncp
      # Cada pedido ao PNCP espera 3 s do anterior, então o teto de páginas cabe no tempo da função.
      CARGA_PAGINAS_MAX  = tostring(max(1, floor((local.limite_laco_s - 15) / 4)))
      CARGA_FUNCAO_BANCO = var.funcao_banco
      # Liga a tabela publicacao, o registro de leitura e a releitura dos dias incompletos (migração 0006 do contato).
      CARGA_GRAVA_PUBLICACAO = var.grava_publicacao ? "1" : "0"
      # Liga a leitura da lista de contratos (migração 0007 do contato). Só vale com a chave de cima ligada. Com o robô
      # de histórico ligado (historico.tf), só ele lê contrato, e o laço fica com as compras.
      CARGA_GRAVA_CONTRATOS = var.grava_contratos && !var.historico_contratos_ligado ? "1" : "0"
      # Liga a marca de produto na gravação da publicação (migração 0008 do contato). Desligada, a publicação entra sem marca.
      CARGA_GRAVA_MARCA = var.grava_marca ? "1" : "0"
      # O intervalo do relógio, em segundos, que a rodada grava na vez do Portal (vez.py). O leitor lento dos contratos
      # antigos usa esse número para saber quando a rodada seguinte começa e não pedir perto dela.
      CARGA_INTERVALO_S = tostring(var.intervalo_pncp_minutos * 60)
    }
  }

  depends_on = [aws_cloudwatch_log_group.laco, aws_iam_role_policy.laco]
}

# A reserva diária: a mesma imagem, outra entrada, 15 minutos por chamada. Ela guarda no S3 até onde leu cada dia, e
# a chamada seguinte (a da varredura diária ou a do relógio da reserva, mais abaixo) continua dali.
resource "aws_lambda_function" "reserva" {
  count         = local.com_laco ? 1 : 0
  function_name = local.nome_reserva
  role          = aws_iam_role.laco.arn
  package_type  = "Image"
  image_uri     = var.imagem_laco_uri
  architectures = ["arm64"]
  memory_size   = 512
  timeout       = 900

  image_config {
    command = ["carga_mapa.laco.handler_reconciliacao"]
  }

  environment {
    variables = {
      CARGA_BALDE           = aws_s3_bucket.dados.bucket
      CARGA_BARRAMENTO      = aws_cloudwatch_event_bus.captacao.name
      CARGA_MODALIDADES     = var.modalidades_reserva
      CARGA_PAGINAS_MAX_DIA = "250"
      # A reserva grava na tabela publicacao o que lê pela rota atualizacao (20/12/2026), para a hora de atualização da
      # compra antiga chegar à cópia do piloto de compras. A mesma Lambda banco e a mesma permissão do laço.
      CARGA_FUNCAO_BANCO     = var.funcao_banco
      CARGA_GRAVA_PUBLICACAO = var.grava_publicacao ? "1" : "0"
      CARGA_GRAVA_MARCA      = var.grava_marca ? "1" : "0"
    }
  }

  depends_on = [aws_cloudwatch_log_group.reserva, aws_iam_role_policy.laco]
}

# A rodada que falha não é repetida pela Lambda: a rodada seguinte do relógio retoma do cursor.
resource "aws_lambda_function_event_invoke_config" "sem_repeticao" {
  for_each = local.com_laco ? {
    laco               = aws_lambda_function.laco[0].function_name
    reserva            = aws_lambda_function.reserva[0].function_name
    historico          = aws_lambda_function.historico[0].function_name
    prorrogacao        = aws_lambda_function.prorrogacao[0].function_name
    outras_modalidades = aws_lambda_function.outras_modalidades[0].function_name
    leitor_lento       = aws_lambda_function.leitor_lento[0].function_name
  } : {}
  function_name          = each.value
  maximum_retry_attempts = 0
}

# ---------- o relógio ----------

data "aws_iam_policy_document" "relogio_assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.conta]
    }
  }
}

resource "aws_iam_role" "relogio" {
  count                = local.com_laco ? 1 : 0
  name                 = "${var.prefixo}-relogio"
  assume_role_policy   = data.aws_iam_policy_document.relogio_assume.json
  permissions_boundary = local.teto_dos_servicos
}

resource "aws_iam_role_policy" "relogio" {
  count = local.com_laco ? 1 : 0
  name  = "chama-o-laco"
  role  = aws_iam_role.relogio[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = "lambda:InvokeFunction"
      Resource = concat([
        aws_lambda_function.laco[0].arn, aws_lambda_function.reserva[0].arn, aws_lambda_function.historico[0].arn,
        aws_lambda_function.prorrogacao[0].arn,
        aws_lambda_function.outras_modalidades[0].arn,
        aws_lambda_function.leitor_lento[0].arn,
      ], var.funcao_banco == "" ? [] : [local.arn_da_funcao_banco],
      var.funcao_banco == "" ? [] : [local.arn_da_leitura_do_modelo])
    }]
  })
}

resource "aws_scheduler_schedule" "laco" {
  count               = local.com_laco ? 1 : 0
  name                = local.nome_laco
  description         = "Chama o laco do PNCP de ${var.intervalo_pncp_minutos} em ${var.intervalo_pncp_minutos} minutos"
  schedule_expression = local.ritmo
  state               = var.laco_ligado ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.laco[0].arn
    role_arn = aws_iam_role.relogio[0].arn

    retry_policy {
      maximum_retry_attempts = 0
    }
  }
}

# O relógio da reserva (09/12/2026). A varredura diária chama a reserva às 06:00, e o dia grande não cabe numa chamada
# de 15 minutos (o de 08/12/2026 passou de 50 páginas). Este relógio chama a mesma função nos horários de
# var.horarios_reserva, na hora de Brasília, e cada chamada continua do cursor que a anterior guardou. A chamada que não
# tem nada a fazer sai em segundos, sem pedir página ao Portal. A função nunca chama a si mesma.
resource "aws_scheduler_schedule" "reserva" {
  count                        = local.com_laco ? 1 : 0
  name                         = local.nome_reserva
  description                  = "Chama a reserva do PNCP nos horarios a mais, para o dia que nao fechou ser retomado"
  schedule_expression          = var.horarios_reserva
  schedule_expression_timezone = "America/Sao_Paulo"
  state                        = var.laco_ligado ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.reserva[0].arn
    role_arn = aws_iam_role.relogio[0].arn
    input    = "{}"

    retry_policy {
      maximum_retry_attempts = 0
    }
  }

  depends_on = [aws_iam_role_policy.relogio]
}

# ---------- a reserva da noite: o dia de hoje, para a compra atualizada chegar antes da cópia das 23:50 ----------
# Sem o leitor próprio de compras do portal, a compra atualizada só chegaria ao piloto depois da reserva da manhã seguinte
# (cerca de 48 horas). Estas 4 chamadas (16:20, 18:20, 20:20 e 22:20, var.horarios_reserva_da_noite) levam {"hoje": true}:
# leem a lista de hoje até onde ela está e guardam o cursor sem fechar o dia, e a chamada da manhã continua dali e fecha.
# A atualização das 22:30 de um dia chega à cópia das 23:50 do dia seguinte, cerca de 26 horas, como era com o leitor.
resource "aws_scheduler_schedule" "reserva_da_noite" {
  count                        = local.com_laco ? 1 : 0
  name                         = "${local.nome_reserva}-noite"
  description                  = "Chama a reserva do PNCP a noite para o dia de hoje, antes da copia das 23:50"
  schedule_expression          = var.horarios_reserva_da_noite
  schedule_expression_timezone = "America/Sao_Paulo"
  state                        = var.laco_ligado ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.reserva[0].arn
    role_arn = aws_iam_role.relogio[0].arn
    input    = jsonencode({ hoje = true })

    retry_policy {
      maximum_retry_attempts = 0
    }
  }

  depends_on = [aws_iam_role_policy.relogio]
}

# ---------- o alarme: 2 horas seguidas com 3 rodadas com erro ou mais ----------
# O laço roda de 15 em 15 minutos, 4 vezes por hora. Até 15/12/2026 o alarme ligava com 3 rodadas com erro em 1 hora, e
# a queda do Portal de madrugada ligou ele dois dias seguidos: em 14/12/2026 às 04:39 e em 15/12/2026 às 04:40, com a
# volta ao normal às 05:24 nos dois dias (histórico do alarme lido em 15/12/2026). Cada subida mandou 1 e-mail sobre
# uma falha que passou sozinha, porque a rodada seguinte continua do cursor. Desde 15/12/2026 (registro, entrada 1041)
# o alarme liga quando duas horas seguidas tiveram, cada uma, 3 rodadas com erro ou mais, a mesma conta do alarme do
# robô de histórico (historico.tf), que é perto de 1 hora e meia de falha. Ligado, manda e-mail pelo tópico do alerta.

resource "aws_cloudwatch_metric_alarm" "laco_com_erro" {
  count               = local.com_laco ? 1 : 0
  alarm_name          = "${local.nome_laco}-com-erro"
  alarm_description   = "O laco do PNCP terminou com erro em 3 rodadas ou mais por hora, em 2 horas seguidas"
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
    FunctionName = aws_lambda_function.laco[0].function_name
  }
}

# ---------- o alarme da reserva: 2 das últimas 6 horas com 2 chamadas com erro ou mais ----------
# A reserva é chamada às 06:00 pela varredura diária e aos 20 e aos 40 minutos de cada hora, das 6 às 11, pelo relógio
# dela: 13 chamadas por dia, 3 na hora das 6 e 2 em cada uma das outras. A queda isolada do Portal não liga o alarme:
# uma queda de 41 minutos, como a de 10/12/2026, derruba no máximo 2 ou 3 chamadas e deixa no máximo 1 hora com 2
# erros, e a chamada seguinte continua do cursor. O alarme liga quando 2 das últimas 6 horas tiveram, cada uma, 2
# chamadas com erro ou mais, que são pelo menos 4 das 13 chamadas do dia. Ligado, manda e-mail pelo tópico do alerta.

resource "aws_cloudwatch_metric_alarm" "reserva_com_erro" {
  count               = local.com_laco ? 1 : 0
  alarm_name          = "${local.nome_reserva}-com-erro"
  alarm_description   = "A reserva do PNCP terminou com erro em 2 chamadas ou mais por hora, em 2 das ultimas 6 horas"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 6
  datapoints_to_alarm = 2
  threshold           = 2
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerta.arn]

  dimensions = {
    FunctionName = aws_lambda_function.reserva[0].function_name
  }
}
