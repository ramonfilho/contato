# A entrega do edital de outro órgão ao redator (item 0.1.9, Decisões 121, 123 e 124 do Ramon, 23/12/2026).
# Entrada: o zip do pacote edital (scripts/aws/montar_pacote_lambda.sh edital) e um de três pedidos: edital_de_fora.sugerir (o objeto), edital_de_fora.adiantar (as 3 chaves) e
# edital_de_fora.texto (a chave).
# O que acontece: no primeiro, a função procura as compras parecidas de outros órgãos no arquivo do dia (contato/indice_de_fora.py), o Haiku escolhe uma das 30
# primeiras ou nenhuma, e ela devolve até 3. No segundo, ela baixa do portal nacional o edital da compra que o servidor escolheu e devolve
# o texto na mesma resposta (contato/entrega_do_edital_de_fora.py). O adiantar baixa antes do clique e
# guarda por 1 dia numa pasta do balde de dados.
# Saída: a função carga-mapa-compras-edital-de-fora, o papel e o grupo de log. Ela fica FORA da rede privada, porque fala com o portal e com
# a API da Anthropic. Não tem endereço público nem segredo próprio, um relógio a chama a cada 5 minutos só para ela ficar acordada, e não grava em banco (os textos ficam 1 dia numa pasta do balde de dados): só responde a quem a chama pela API da
# Lambda com permissão do IAM. O toque custa cerca de US$ 0,01 por mês, e o alarme de erro US$ 0,10.

locals {
  nome_compras_edital_de_fora = "${var.prefixo}-compras-edital-de-fora"
}

variable "pacote_edital_zip" {
  description = "O caminho do zip da entrega do edital de outro órgão (scripts/aws/montar_pacote_lambda.sh edital), visto da pasta em que o terraform roda. O zip precisa existir antes do plano."
  type        = string
  default     = "../../dist/contato_lambda_edital_arm64.zip"
}

variable "busca_de_fora_no_arquivo" {
  description = "A busca de compras de outros órgãos lê o arquivo do dia (contato/indice_de_fora.py) em vez do banco da captação. Só liga depois de a tarefa indice_de_fora ter montado o primeiro arquivo: sem ele a função responde busca_falhou. Ligada pelas Decisões 155 e 164 (23/12/2026)."
  type        = bool
  default     = true
}

variable "busca_de_fora_le_20" {
  description = "O modelo lê as 20 primeiras compras da busca em outros órgãos em vez das 10. Ligada pela Decisão 206 (23/12/2026), depois do julgamento cego: compra certa entre as 3 em 37, 36 e 36 de 41 pedidos, contra 33, 35 e 33, por US$ 0,0002 a mais por pedido. Em false, volta às 10."
  type        = bool
  default     = true
}

variable "busca_de_fora_le_30" {
  description = "O modelo lê as 30 primeiras compras da busca em outros órgãos, para a de maior nota chegar a ele mesmo sendo de fora de Minas. Ligada pela Decisão 219 (23/12/2026): no julgamento cego foi a única forma a passar na régua, com 36, 36 e 35 de 41 pedidos. Em false, valem as 20 de busca_de_fora_le_20."
  type        = bool
  default     = true
}

variable "busca_de_fora_reserva_8" {
  description = "Das compras que o modelo lê na busca em outros órgãos, 8 são as de maior nota de qualquer estado, e o resto segue a ordem da busca, com Minas na frente. Fica desligada: no julgamento cego deu 35 de 41 nas 3 rodadas, abaixo da régua de 36 (Decisão 219, 23/12/2026). Junto com a leitura de 30, são 22 na ordem da busca e 8 pela nota."
  type        = bool
  default     = false
}

variable "busca_de_fora_outros_nomes" {
  description = "O modelo escreve de 3 a 5 outros nomes do pedido, e a busca em outros órgãos roda também com eles. Desligada até o julgamento cego (Decisão 219, 23/12/2026)."
  type        = bool
  default     = false
}

variable "toque_do_edital_de_fora_ligado" {
  description = "Cria um relógio que chama a função a cada 5 minutos, para a primeira busca não esperar a partida fria. Desligado, o relógio não existe. Ligado pela Decisão 164 (23/12/2026)."
  type        = bool
  default     = true
}

data "aws_iam_policy_document" "compras_edital_de_fora" {
  statement {
    sid       = "Log"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.compras_edital_de_fora.arn}:*"]
  }
  statement {
    sid       = "ChamaABuscaNosOutrosOrgaos"
    actions   = ["lambda:InvokeFunction"]
    resources = ["arn:aws:lambda:${var.regiao}:${local.conta}:function:${var.funcao_banco}"]
  }
  # O arquivo da busca (contato/indice_de_fora.py), que a tarefa indice_de_fora do fluxo das 06:00 monta: só leitura.
  statement {
    sid       = "LeOArquivoDaBusca"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.dados.arn}/indice_de_fora/*"]
  }
  # O depósito de 1 dia e o que já se viu de cada compra: só as pastas textos_de_fora/ e editais_vistos/ do balde de dados. Apagar, só o arquivo da vez.
  statement {
    sid       = "TextosDeUmDia"
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${aws_s3_bucket.dados.arn}/textos_de_fora/*", "${aws_s3_bucket.dados.arn}/editais_vistos/*"]
  }
  statement {
    sid       = "SoltaAVez"
    actions   = ["s3:DeleteObject"]
    resources = ["${aws_s3_bucket.dados.arn}/textos_de_fora/vez.json"]
  }
  # Sem poder listar, o S3 responde acesso negado, e não ausente, para o texto que ainda não foi baixado.
  statement {
    sid       = "SabeOQueFaltaNaPasta"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.dados.arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["textos_de_fora/*", "editais_vistos/*"]
    }
  }
  # O juiz é o mesmo da tela (contato/juiz_da_base_de_leitura.py), com o mesmo parâmetro cifrado. O Terraform só passa o nome.
  statement {
    sid       = "LeAChaveDaAnthropicDoJuiz"
    actions   = ["ssm:GetParameter"]
    resources = ["arn:aws:ssm:${var.regiao}:${local.conta}:parameter${var.leitura_do_modelo_parametro_da_chave}"]
  }
}

resource "aws_iam_role" "compras_edital_de_fora" {
  name                 = local.nome_compras_edital_de_fora
  assume_role_policy   = data.aws_iam_policy_document.lambda_assume.json
  permissions_boundary = local.teto_dos_servicos
}

resource "aws_iam_role_policy" "compras_edital_de_fora" {
  name   = "busca-escolhe-e-grava-o-proprio-log"
  role   = aws_iam_role.compras_edital_de_fora.id
  policy = data.aws_iam_policy_document.compras_edital_de_fora.json
}

resource "aws_cloudwatch_log_group" "compras_edital_de_fora" {
  name              = "/aws/lambda/${local.nome_compras_edital_de_fora}"
  retention_in_days = var.dias_de_log
}

resource "aws_lambda_function" "compras_edital_de_fora" {
  function_name = local.nome_compras_edital_de_fora
  role          = aws_iam_role.compras_edital_de_fora.arn
  runtime       = "python3.13"
  handler       = "contato.entrega_do_edital_de_fora.handler"
  architectures = ["arm64"]
  memory_size   = 1769 # a memória que dá um processador inteiro à função: o texto do PDF pesa em CPU
  timeout       = 90   # sugerir: a busca e o modelo, até uns 16 s. texto e adiantar: a lista, os 3 s entre dois pedidos ao portal e o arquivo

  filename         = var.pacote_edital_zip
  source_code_hash = filebase64sha256(var.pacote_edital_zip)

  environment {
    variables = {
      CONTATO_ENTREGA_FUNCAO_DA_BUSCA = var.funcao_banco
      CONTATO_ENTREGA_BALDE           = aws_s3_bucket.dados.bucket
      CONTATO_ENTREGA_LE_20           = var.busca_de_fora_le_20 ? "1" : "0"
      CONTATO_ENTREGA_LE_30           = var.busca_de_fora_le_30 ? "1" : "0"
      CONTATO_ENTREGA_RESERVA_8       = var.busca_de_fora_reserva_8 ? "1" : "0"
      CONTATO_ENTREGA_OUTROS_NOMES    = var.busca_de_fora_outros_nomes ? "1" : "0"
      # com o balde a busca lê o arquivo, e vazio ela volta a perguntar à função do banco
      CONTATO_ENTREGA_BALDE_DO_INDICE = var.busca_de_fora_no_arquivo ? aws_s3_bucket.dados.bucket : ""
      # o nome do parâmetro da chave do juiz, nunca o valor
      CONTATO_ENTREGA_PARAMETRO_DO_JUIZ = var.leitura_do_modelo_parametro_da_chave
    }
  }

  depends_on = [aws_cloudwatch_log_group.compras_edital_de_fora, aws_iam_role_policy.compras_edital_de_fora]
}

# A preparação perde a validade em 60 s e nunca é repetida: com as 10 vagas da conta ocupadas ela desiste, e o clique baixa na hora.
resource "aws_lambda_function_event_invoke_config" "compras_edital_de_fora" {
  function_name                = aws_lambda_function.compras_edital_de_fora.function_name
  maximum_event_age_in_seconds = 60
  maximum_retry_attempts       = 0
}

# A tela (a página das 3 compras) chama as duas operações desta função, e só esta função.
resource "aws_iam_role_policy" "compras_tela_chama_o_edital_de_fora" {
  name = "chama-a-entrega-do-edital-de-fora"
  role = aws_iam_role.compras_tela.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid      = "ChamaAEntregaDoEditalDeFora"
      Effect   = "Allow"
      Action   = "lambda:InvokeFunction"
      Resource = aws_lambda_function.compras_edital_de_fora.arn
    }]
  })
}

# O toque que mantém a função acordada, com o arquivo da busca já aberto. Ele segura um ambiente só: com a função ocupada
# por outra chamada (o adiantar leva uns 22 s), a busca seguinte ainda pega a partida fria.
resource "aws_iam_role_policy" "compras_relogio_toca_o_edital_de_fora" {
  count = var.toque_do_edital_de_fora_ligado ? 1 : 0
  name  = "toca-a-entrega-do-edital-de-fora"
  role  = aws_iam_role.compras_relogio.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "lambda:InvokeFunction"
      Resource = aws_lambda_function.compras_edital_de_fora.arn
    }]
  })
}

resource "aws_scheduler_schedule" "compras_toque_do_edital_de_fora" {
  count               = var.toque_do_edital_de_fora_ligado ? 1 : 0
  name                = "${var.prefixo}-compras-toque-edital-de-fora"
  description         = "Toque a cada 5 minutos na função das 3 compras de outros órgãos: abre o arquivo da busca e responde, sem buscar"
  schedule_expression = "rate(5 minutes)"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.compras_edital_de_fora.arn
    role_arn = aws_iam_role.compras_relogio.arn
    input    = jsonencode({ toque = "edital_de_fora" })

    retry_policy {
      maximum_retry_attempts = 0
    }
  }

  depends_on = [aws_iam_role_policy.compras_relogio_toca_o_edital_de_fora]
}

# Toda função que um relógio chama tem alarme de erro (Decisão 80, tests/test_alarmes.py). Este nasce junto com o toque, a US$ 0,10 por mês.
resource "aws_cloudwatch_metric_alarm" "compras_edital_de_fora_com_erro" {
  count               = var.toque_do_edital_de_fora_ligado ? 1 : 0
  alarm_name          = "${local.nome_compras_edital_de_fora}-erro"
  alarm_description   = "A função das 3 compras de outros órgãos terminou com erro. O motivo está no registro dela."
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
    FunctionName = aws_lambda_function.compras_edital_de_fora.function_name
  }
}
