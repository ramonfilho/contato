# A conferência de prorrogação (09/12/2026). Entrada: o relógio próprio, uma vez por dia, às 08:45 de Brasília. O que
# acontece: a mesma imagem do laço, pela entrada carga_mapa.prorrogacao.handler, pede à Lambda banco a fila dos
# contratos marcados com produto que estão perto do fim da vigência ou venceram há até 12 meses, e relê cada um no
# Portal com dois pedidos (a página do contrato e a lista de termos dele). Saída: o fim de vigência achado na tabela
# publicacao (as 5 colunas da conferência), pela Lambda banco, e uma linha de log por rodada, com os contratos conferidos, os
# prorrogados e os pedidos feitos ao Portal. A rodada não usa cursor no S3 nem o registro de leitura: o que ela já
# conferiu fica na tabela dela, e o contrato conferido só volta à fila 7 dias depois. Por isso ela não disputa cursor
# com o laço de 15 minutos, com a reserva nem com o robô de histórico, e o tempo dela é o da função dela (900 s,
# parando de pedir 165 s antes do fim, desde 13/12/2026). Uma rodada por dia basta, porque a releitura de cada contrato é semanal.

locals {
  nome_prorrogacao = "${var.prefixo}-conferencia-prorrogacao"
  # A conferência grava pela Lambda banco na tabela da migração 0009, então só anda com a tabela publicacao ligada.
  # Para desligar, uma PR põe false em var.conferencia_prorrogacao_ligada: o relógio para, e a função continua.
  prorrogacao_ligada = var.conferencia_prorrogacao_ligada && var.grava_publicacao
}

resource "aws_cloudwatch_log_group" "prorrogacao" {
  name              = "/aws/lambda/${local.nome_prorrogacao}"
  retention_in_days = var.dias_de_log
}

resource "aws_lambda_function" "prorrogacao" {
  count         = local.com_laco ? 1 : 0
  function_name = local.nome_prorrogacao
  role          = aws_iam_role.laco.arn
  package_type  = "Image"
  image_uri     = var.imagem_laco_uri
  architectures = ["arm64"]
  memory_size   = 256
  timeout       = 900

  image_config {
    command = ["carga_mapa.prorrogacao.handler"]
  }

  environment {
    variables = {
      CARGA_FUNCAO_BANCO = var.funcao_banco
      # O teto de pedidos ao Portal por rodada. Cada contrato custa dois pedidos.
      CARGA_PEDIDOS_PRORROGACAO = tostring(var.pedidos_conferencia_prorrogacao)
      # Os CNPJs dos órgãos do cliente: os contratos deles são relidos mesmo sem marca de produto.
      CARGA_ORGAOS_DO_CLIENTE = join(",", var.orgaos_do_cliente_na_prorrogacao)
      # As dúvidas da classificação (carga_mapa/duvidas.py) andam de carona nesta função: ela grava os lotes das
      # dúvidas abertas e lê as respostas da pessoa em estado/duvidas_da_classificacao/ do bucket, onde o papel
      # do leitor já grava e lê. Para desligar, uma PR põe false em var.duvidas_da_classificacao_ligadas.
      CARGA_BALDE           = aws_s3_bucket.dados.bucket
      CARGA_DUVIDAS_LIGADAS = var.duvidas_da_classificacao_ligadas ? "1" : "0"
      # O tópico do e-mail das dúvidas (duvidas.tf): com dúvida aberta, a rodada publica a lista nele.
      CARGA_TOPICO_DAS_DUVIDAS = aws_sns_topic.duvidas.arn
      # A planilha das dúvidas (duvidas.tf): o id dela e o nome do parâmetro cifrado com a chave da conta de serviço.
      CARGA_PLANILHA_DAS_DUVIDAS  = var.planilha_das_duvidas
      CARGA_PARAMETRO_DA_PLANILHA = var.parametro_da_planilha_das_duvidas
      # A aba "Órgãos com potencial" da mesma planilha (carga_mapa/orgaos_com_potencial.py): a chave que liga a
      # escrita diária da aba e o corte opcional da lista. Para desligar a aba ou ligar o corte, uma PR troca o valor
      # de var.orgaos_com_potencial_ligados ou de var.orgaos_so_com_contrato_ou_compra.
      CARGA_ORGAOS_COM_POTENCIAL_LIGADOS     = var.orgaos_com_potencial_ligados ? "1" : "0"
      CARGA_ORGAOS_SO_COM_CONTRATO_OU_COMPRA = var.orgaos_so_com_contrato_ou_compra ? "1" : "0"
    }
  }

  depends_on = [aws_cloudwatch_log_group.prorrogacao, aws_iam_role_policy.laco]
}

resource "aws_scheduler_schedule" "prorrogacao" {
  count                        = local.com_laco ? 1 : 0
  name                         = local.nome_prorrogacao
  description                  = "Chama a conferencia de prorrogacao uma vez por dia"
  schedule_expression          = var.horario_conferencia_prorrogacao
  schedule_expression_timezone = "America/Sao_Paulo"
  state                        = local.prorrogacao_ligada ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.prorrogacao[0].arn
    role_arn = aws_iam_role.relogio[0].arn

    retry_policy {
      maximum_retry_attempts = 0
    }
  }

  depends_on = [aws_iam_role_policy.relogio]
}

# ---------- o alarme: a rodada do dia terminou com erro ----------
# O molde é o alarme do leitor (laco.tf), que roda de 15 em 15 minutos e espera 3 erros em 1 hora. A conferência roda
# uma vez por dia e o relógio não repete a rodada que falha, então 1 erro já liga o alarme. A janela é de 1 hora desde
# 13/12/2026: com a janela de 24 horas, a rodada que falha dois dias seguidos deixava o alarme ligado sem voltar ao
# normal, e o segundo dia não mandava e-mail. A janela é de 5 minutos desde 22/12/2026 (Decisão 95): com 1 hora, um erro
# só prendia o alarme umas 3 horas (a explicação e a medida estão em alerta.tf, no alarme funcao_com_erro). É este
# alarme que avisa do arquivo de respostas recusado e da rodada das dúvidas que não gravou arquivo (carga_mapa/duvidas.py).
# São 4 janelas desde 24/12/2026, e 1 erro ainda basta: a função pode durar 900 s, a métrica leva a hora do começo da
# chamada, e com 1 janela a falha perto do fim do tempo não avisava (a medida está em alerta.tf, janelas_do_alarme_de_erro).

resource "aws_cloudwatch_metric_alarm" "prorrogacao_com_erro" {
  count               = local.com_laco ? 1 : 0
  alarm_name          = "${local.nome_prorrogacao}-com-erro"
  alarm_description   = "A conferencia de prorrogacao terminou com erro na rodada do dia"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 4
  datapoints_to_alarm = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerta.arn]

  dimensions = {
    FunctionName = aws_lambda_function.prorrogacao[0].function_name
  }
}
