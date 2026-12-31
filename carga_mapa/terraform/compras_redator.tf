# A função só do redator (decisão "onde a escrita roda", 27/12/2026): escreve o estudo técnico e o termo de referência de uma compra.
# Entrada: o mesmo zip da tela (scripts/aws/montar_pacote_lambda.sh tela) e o pedido redator.escrever, que a tela manda sem esperar a resposta.
# O que acontece: contato/lambdas/redator.py pega a vez de escrever o documento, chama o modelo e grava cada parte pela função do banco. Documento que
# não cabe nos 15 minutos segue em outra chamada da própria função, no máximo 6. Não existe fila de pedidos.
# Saída: a função carga-mapa-compras-redator, o papel, o grupo de log e o alarme de erro, no mesmo canal dos outros avisos.
# Custo da máquina, por mês (ARM, 1 GB, US$ 0,0000133334 por GB-segundo, uns 120 s por documento): US$ 0,10 do alarme com 0 documentos, US$ 0,26 com 100 e
# US$ 1,75 com 1.000. O texto do modelo é à parte: US$ 0,78 no estudo medido em 27/12/2026.
# A função nasce desligada: sem redator_ligado ela responde "desligado" e não chama o modelo.

locals {
  nome_compras_redator = "${var.prefixo}-compras-redator"
  arn_compras_redator  = "arn:aws:lambda:${var.regiao}:${local.conta}:function:${local.nome_compras_redator}"
  chave_do_redator     = coalesce(var.redator_parametro_da_chave, var.leitura_do_modelo_parametro_da_chave)
  # a chave e, ao lado, a configuração do crédito, sem segredo, que o comando da troca escreve (contato/gasto_da_chave.py)
  chave_e_credito = [for fim in ["", "_credito"] : "arn:aws:ssm:${var.regiao}:${local.conta}:parameter${local.chave_do_redator}${fim}"]
  escrita_da_compra = {
    CONTATO_ESCRITA_DA_COMPRA       = var.escrita_da_compra
    CONTATO_PERGUNTAS_POR_DOCUMENTO = tostring(var.perguntas_por_documento)
    CONTATO_PERGUNTAS_POR_COMPRA    = tostring(var.perguntas_por_compra)
  }
}

variable "redator_ligado" {
  description = "Deixa o redator chamar o modelo, que é pago. Desligado, a função responde sem gastar nada."
  type        = bool
  default     = false
}

# A escrita nova do estudo técnico e do termo de referência (contato/escrita_da_compra.py). As três funções recebem os mesmos valores, porque a do banco escreve, a da tela mostra e a do
# redator chama o modelo. Qualquer valor fora de sem_ia e agente_redator deixa o sistema como ele é sem a escrita nova.
variable "escrita_da_compra" {
  description = "Quem escreve o estudo técnico e o termo de referência: desligada (o de antes), sem_ia (só código) ou agente_redator (com o modelo)."
  type        = string
  default     = "desligada"

  validation {
    condition     = contains(["desligada", "sem_ia", "agente_redator"], var.escrita_da_compra)
    error_message = "escrita_da_compra aceita desligada, sem_ia ou agente_redator."
  }
}

variable "perguntas_por_documento" {
  description = "O máximo de perguntas que um documento faz à pessoa, na escrita nova."
  type        = number
  default     = 5
}

variable "perguntas_por_compra" {
  description = "O máximo de perguntas que uma compra faz à pessoa, somando o estudo técnico e o termo de referência, na escrita nova."
  type        = number
  default     = 5
}

variable "redator_parametro_da_chave" {
  description = "O nome do parâmetro cifrado com a chave da Anthropic que paga o redator, nunca o valor. Vazio, vale o mesmo do juiz da tela."
  type        = string
  default     = null
}

data "aws_iam_policy_document" "compras_redator" {
  statement {
    sid       = "Log"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.compras_redator.arn}:*"]
  }
  statement {
    sid     = "ChamaOBancoOEditalDeForaEAEtapaSeguinte"
    actions = ["lambda:InvokeFunction"]
    resources = [
      "arn:aws:lambda:${var.regiao}:${local.conta}:function:${local.nome_compras_banco_da_tela}",
      aws_lambda_function.compras_edital_de_fora.arn,
      local.arn_compras_redator,
    ]
  }
  statement {
    sid       = "LeAChaveDoModelo"
    actions   = ["ssm:GetParameter"]
    resources = local.chave_e_credito
  }
  # No fim de cada documento a função soma o gasto da chave e avisa quando o crédito está acabando (contato/gasto_da_chave.py). A leitura de métrica não aceita
  # recurso mais estreito que "*".
  statement {
    sid       = "SomaOGastoDaChave"
    actions   = ["cloudwatch:GetMetricData"]
    resources = ["*"]
  }
  statement {
    sid       = "MandaOAviso"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.alerta.arn]
  }
}

resource "aws_iam_role" "compras_redator" {
  name                 = local.nome_compras_redator
  assume_role_policy   = data.aws_iam_policy_document.lambda_assume.json
  permissions_boundary = local.teto_dos_servicos
}

resource "aws_iam_role_policy" "compras_redator" {
  name   = "escreve-pela-funcao-do-banco"
  role   = aws_iam_role.compras_redator.id
  policy = data.aws_iam_policy_document.compras_redator.json
}

resource "aws_cloudwatch_log_group" "compras_redator" {
  name              = "/aws/lambda/${local.nome_compras_redator}"
  retention_in_days = var.dias_de_log
}

resource "aws_lambda_function" "compras_redator" {
  function_name = local.nome_compras_redator
  role          = aws_iam_role.compras_redator.arn
  runtime       = "python3.13"
  handler       = "contato.lambdas.redator.handler"
  architectures = ["arm64"]
  memory_size   = 1024
  timeout       = 900

  filename         = var.pacote_tela_zip
  source_code_hash = filebase64sha256(var.pacote_tela_zip)

  environment {
    variables = merge(local.escrita_da_compra, {
      CONTATO_REDATOR_FUNCAO_BANCO          = local.nome_compras_banco_da_tela
      CONTATO_REDATOR_FUNCAO_EDITAL_DE_FORA = local.nome_compras_edital_de_fora
      CONTATO_REDATOR_PARAMETRO_DA_CHAVE    = local.chave_do_redator # o nome, nunca o valor
      CONTATO_TOPICO_DO_ALERTA              = aws_sns_topic.alerta.arn
      CONTATO_GRUPO_DOS_AVISOS              = aws_cloudwatch_log_group.compras_redator.name # o nome de cada aviso já mandado
      CONTATO_REDATOR_LIGADO                = var.redator_ligado ? "1" : "0"
    })
  }

  depends_on = [aws_cloudwatch_log_group.compras_redator, aws_iam_role_policy.compras_redator]
}

# A nuvem não repete a rodada que morreu (tests/test_registro_de_rodada.py). Quem continua é a página do documento: ela pergunta ao banco, vê que a escrita parou e chama o redator
# de novo, da parte em que ele parou (contato/tela_do_documento.py, _pedaco).
# Vagas: cada documento sendo escrito ocupa uma das 1.000 execuções ao mesmo tempo que a conta permite (lida em 27/12/2026, e o maior uso em 14 dias foi de 296).
# Quem falta primeiro é a conexão do banco: o usuário das funções tem 10, e por isso cada documento grava uma parte de cada vez (contato/lambdas/redator.py, Banco).
resource "aws_lambda_function_event_invoke_config" "compras_redator" {
  function_name                = aws_lambda_function.compras_redator.function_name
  maximum_event_age_in_seconds = 3600
  maximum_retry_attempts       = 0
}

resource "aws_iam_role_policy" "compras_tela_chama_o_redator" {
  name = "chama-o-redator"
  role = aws_iam_role.compras_tela.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid      = "ChamaORedator"
      Effect   = "Allow"
      Action   = "lambda:InvokeFunction"
      Resource = aws_lambda_function.compras_redator.arn
    }]
  })
}

# 4 janelas de 5 minutos: a métrica leva a hora do começo da rodada, e a rodada pode durar 15 minutos (tests/test_alarmes.py).
resource "aws_cloudwatch_metric_alarm" "compras_redator_com_erro" {
  alarm_name          = "${local.nome_compras_redator}-erro"
  alarm_description   = "Um documento parou no meio. O registro da função diz qual e por quê. A rodada seguinte já tenta sozinha, da parte em que parou."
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
    FunctionName = aws_lambda_function.compras_redator.function_name
  }
}
