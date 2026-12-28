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
}

# A leitura forte do documento pronto (contato/redator_leitura_forte.py). Custa uns US$ 0,50 por compra na chave paga, e por isso nasce desligada.
variable "redator_leitura_forte" {
  type        = bool
  default     = false
  description = "Liga a leitura forte do estudo e do termo antes de ficarem prontos"
}

# A lei da compra dentro do estudo e do termo (contato/lei_da_compra.py). Custa uns US$ 0,17 por compra na chave paga, e por isso nasce desligada.
variable "redator_lei_da_compra" {
  type        = bool
  default     = false
  description = "Liga a consulta a lei depois da confirmacao do pedido e a conferencia dela no estudo e no termo"
}

variable "redator_ligado" {
  description = "Deixa o redator chamar o modelo, que é pago. Desligado, a função responde sem gastar nada."
  type        = bool
  default     = false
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
      local.arn_compras_sentido, # a mesma busca da página, quando a pessoa fecha a página antes de o modelo ser escolhido (contato/segue_sozinho.py)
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
    variables = {
      CONTATO_REDATOR_FUNCAO_BANCO          = local.nome_compras_banco_da_tela
      CONTATO_REDATOR_FUNCAO_EDITAL_DE_FORA = local.nome_compras_edital_de_fora
      CONTATO_REDATOR_PARAMETRO_DA_CHAVE    = local.chave_do_redator # o nome, nunca o valor
      CONTATO_TOPICO_DO_ALERTA              = aws_sns_topic.alerta.arn
      CONTATO_GRUPO_DOS_AVISOS              = aws_cloudwatch_log_group.compras_redator.name # o nome de cada aviso já mandado
      CONTATO_REDATOR_LIGADO                = var.redator_ligado ? "1" : "0"
      CONTATO_REDATOR_LEITURA_FORTE         = var.redator_leitura_forte ? "1" : "0"
      CONTATO_REDATOR_LEI_DA_COMPRA         = var.redator_lei_da_compra ? "1" : "0"
      # o que contato/segue_sozinho.py usa na tela, para escolher o modelo e começar o estudo com a página fechada
      CONTATO_TELA_FUNCAO_EDITAL_DE_FORA = local.nome_compras_edital_de_fora
      CONTATO_TELA_FUNCAO_REDATOR        = var.redator_ligado ? local.nome_compras_redator : ""
      CONTATO_TELA_PARAMETRO_DO_JUIZ     = local.chave_do_redator
      CONTATO_FUNCAO_DO_SENTIDO          = local.nome_compras_sentido
    }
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
