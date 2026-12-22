# A leitura diária dos contratos suspeitos pelo modelo da nuvem (13/12/2026), o passo 3 do desenho da classificação
# (decisões 986 e 987 do registro do Escritório: "Revisar tudo." e "Tudo rodando na nuvem, de forma automática, na
# frequência que for necessária. Se os contratos são diários, a análise é diária.").
#
# Entrada: o relógio, no ritmo var.horario_leitura_do_modelo (de hora em hora). O que acontece: a mesma imagem do
# laço, pela entrada carga_mapa.leitura_do_modelo.handler. Com um trabalho em curso no Bedrock, a função só pergunta
# como ele está, e quando ele acaba ela lê as respostas no S3 e grava cada uma pela função do banco
# (classificacoes.gravar_do_modelo). Sem trabalho em curso, e uma vez por dia, ela pede à função do banco os pares sem
# resposta (classificacoes.sem_resposta), monta o arquivo do lote com o texto do critério, calcula o custo máximo do
# volume inteiro, grava o custo no log, para se ele passar do teto em dólares do código (carga_mapa/lote_modelo.py) e,
# passando, pede o trabalho à função carga-mapa-lote-modelo (lote_modelo.tf). Saída: as linhas da tabela
# classificacao_do_contrato_potencial com a origem modelo_da_nuvem, e uma linha de log por chamada.
#
# A leitura nasce DESLIGADA (var.leitura_do_modelo_ligada = false): o relógio fica parado e a função recusa a rodada
# do relógio. O teste de 100 contratos é chamado à mão, com {"op": "roda", "teste": true}, e roda com ela desligada.
# Ligar é uma PR que põe true na variável, depois do aviso ao Ramon.
#
# O banco é pequeno (db.t4g.micro). A função fala com ele só pela função do banco, um pedido por vez. O relógio chama
# de hora em hora e a função tem 300 s, então duas rodadas do relógio nunca rodam juntas.

locals {
  nome_leitura_do_modelo   = "${var.prefixo}-leitura-do-modelo"
  arn_da_leitura_do_modelo = "arn:aws:lambda:${var.regiao}:${local.conta}:function:${local.nome_leitura_do_modelo}"
  arn_da_funcao_do_lote    = "arn:aws:lambda:${var.regiao}:${local.conta}:function:${local.nome_lote_modelo}"
  com_leitura_do_modelo    = local.com_laco && var.funcao_banco != ""

  # O modo direto da leitura (13/12/2026): um par por chamada ao modelo, sem esperar juntar 100, por uma de duas rotas
  # (carga_mapa/rota_do_modelo.py). Nasce desligado: o modo padrão é "lote" e a rota padrão é "amazon", os de hoje.
  # O papel desta função ainda não tem a permissão de chamar o modelo nem a de ler o parâmetro da chave. As duas
  # regras estão descritas no O_QUE_EXISTE.md e entram por decisão do Ramon, antes de ligar o modo direto.
  ambiente_do_modo_direto = {
    CARGA_LEITURA_MODO                 = var.leitura_do_modelo_modo
    CARGA_LEITURA_ROTA                 = var.leitura_do_modelo_rota
    CARGA_LEITURA_PAUSA_EM_SEGUNDOS    = tostring(var.leitura_do_modelo_pausa_em_segundos)
    CARGA_LEITURA_CHAMADAS_POR_MINUTO  = tostring(var.leitura_do_modelo_chamadas_por_minuto)
    CARGA_PERFIL_DIRETO                = local.perfil_do_lote
    CARGA_MODELO_ANTHROPIC             = var.leitura_do_modelo_modelo_anthropic
    CARGA_PARAMETRO_DA_CHAVE_ANTHROPIC = var.leitura_do_modelo_parametro_da_chave
  }
}

resource "aws_iam_role" "leitura_do_modelo" {
  name                 = local.nome_leitura_do_modelo
  assume_role_policy   = data.aws_iam_policy_document.lambda_assume.json
  permissions_boundary = local.teto_dos_servicos
}

data "aws_iam_policy_document" "leitura_do_modelo" {
  statement {
    sid       = "Log"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.leitura_do_modelo.arn}:*"]
  }

  # A função grava a entrada do lote, o mapa dos pares e o estado da rodada na pasta de entrada, e lê os três.
  statement {
    sid       = "EntradaDoLote"
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = [local.arn_entrada_do_lote]
  }

  # Da saída ela só lê as respostas que o Bedrock gravou.
  statement {
    sid       = "SaidaDoLote"
    actions   = ["s3:GetObject"]
    resources = [local.arn_saida_do_lote]
  }

  # A listagem acha os arquivos de resposta na pasta de saída, e sem ela o S3 responde 403 em vez de NoSuchKey.
  statement {
    sid       = "Listar"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.dados.arn]
  }

  # Ela chama só duas funções: a do banco (ler os pares e gravar as respostas) e a do lote (pedir e acompanhar).
  statement {
    sid       = "ChamaOBancoEOLote"
    actions   = ["lambda:InvokeFunction"]
    resources = [local.arn_da_funcao_banco, local.arn_da_funcao_do_lote]
  }

  # A chave da Anthropic (13/12/2026). A segunda leitura (o Claude Fable 5.2 lê as dúvidas, decisão do Ramon de
  # 13/12/2026: "Pode ir de fable direto") e o ensaio pela rota da Anthropic leem só este parâmetro cifrado, e só leem.
  # A regra do Bedrock para o modo direto pela rota da Amazon continua fora, por decisão dele.
  statement {
    sid       = "LeAChaveDaAnthropic"
    actions   = ["ssm:GetParameter"]
    resources = ["arn:aws:ssm:${var.regiao}:${local.conta}:parameter${var.leitura_do_modelo_parametro_da_chave}"]
  }
}

resource "aws_iam_role_policy" "leitura_do_modelo" {
  name   = "le-os-pares-pede-o-lote-grava-as-respostas"
  role   = aws_iam_role.leitura_do_modelo.id
  policy = data.aws_iam_policy_document.leitura_do_modelo.json
}

resource "aws_cloudwatch_log_group" "leitura_do_modelo" {
  name              = "/aws/lambda/${local.nome_leitura_do_modelo}"
  retention_in_days = var.dias_de_log
}

resource "aws_lambda_function" "leitura_do_modelo" {
  count         = local.com_leitura_do_modelo ? 1 : 0
  function_name = local.nome_leitura_do_modelo
  role          = aws_iam_role.leitura_do_modelo.arn
  package_type  = "Image"
  image_uri     = var.imagem_laco_uri
  architectures = ["arm64"]
  memory_size   = 256
  timeout       = 300

  image_config {
    command = ["carga_mapa.leitura_do_modelo.handler"]
  }

  environment {
    variables = merge({
      CARGA_BALDE                    = aws_s3_bucket.dados.bucket
      CARGA_FUNCAO_BANCO             = var.funcao_banco
      CARGA_FUNCAO_LOTE              = local.nome_lote_modelo
      CARGA_LEITURA_DO_MODELO_LIGADA = tostring(var.leitura_do_modelo_ligada)
      CARGA_LEITURA_PARES_POR_RODADA = tostring(var.leitura_do_modelo_pares_por_rodada)
    }, local.ambiente_do_modo_direto)
  }

  depends_on = [aws_cloudwatch_log_group.leitura_do_modelo, aws_iam_role_policy.leitura_do_modelo]
}

resource "aws_scheduler_schedule" "leitura_do_modelo" {
  count                        = local.com_leitura_do_modelo ? 1 : 0
  name                         = local.nome_leitura_do_modelo
  description                  = "Chama a leitura diaria dos contratos suspeitos pelo modelo da nuvem"
  schedule_expression          = var.horario_leitura_do_modelo
  schedule_expression_timezone = "America/Sao_Paulo"
  state                        = var.leitura_do_modelo_ligada ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.leitura_do_modelo[0].arn
    role_arn = aws_iam_role.relogio[0].arn
    input    = jsonencode({ op = "roda" })

    retry_policy {
      maximum_retry_attempts = 0
    }
  }

  depends_on = [aws_iam_role_policy.relogio]
}

# O alarme: uma chamada terminou com erro (a função do banco ou a do lote recusou um pedido, o volume custa mais que
# o limite da rodada, o trabalho do lote morreu ou os pares esperam juntar há dias). O relógio não repete a chamada que falha, então 1
# erro já liga o alarme. A janela é de 1 hora desde 13/12/2026: com a janela de 24 horas o alarme ligou às 15:12 de
# 13/12/2026 e ficaria ligado até as 15:12 do dia seguinte, e alarme que já está ligado não manda e-mail de um erro
# novo. Desde 22/12/2026 (Decisão 95) a janela é de 5 minutos: com 1 hora, um erro só prendia o alarme umas 3 horas (a
# explicação e a medida estão em alerta.tf, no alarme funcao_com_erro), e com 5 minutos ele volta ao normal uns 15
# minutos depois e avisa de novo no erro seguinte.
resource "aws_cloudwatch_metric_alarm" "leitura_do_modelo_com_erro" {
  count               = local.com_leitura_do_modelo ? 1 : 0
  alarm_name          = "${local.nome_leitura_do_modelo}-com-erro"
  alarm_description   = "A leitura diaria pelo modelo da nuvem terminou com erro"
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
    FunctionName = aws_lambda_function.leitura_do_modelo[0].function_name
  }
}
