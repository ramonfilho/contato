# O lote do modelo de linguagem na nuvem (12/12/2026), para a passada mensal que classifica os contratos novos.
#
# Entrada: um arquivo JSONL em s3://<balde>/modelo/entrada/<lote>/, uma linha por contrato, no formato de lote do
# Bedrock (recordId e modelInput, a mensagem ao modelo com o max_tokens da resposta). O que acontece: alguém chama a
# função carga-mapa-lote-modelo com a operação "pede". A função lê o arquivo, confere as linhas e o custo máximo contra
# o teto em dólares do código (carga_mapa/lote_modelo.py) e pede ao Bedrock um trabalho em lote
# (CreateModelInvocationJob), com o perfil de inferência dos Estados Unidos e o papel carga-mapa-lote-modelo-bedrock.
# O Bedrock assume esse papel, lê a entrada, chama o modelo em cada linha e grava as respostas em
# s3://<balde>/modelo/saida/<lote>/. Saída: o ARN do trabalho na resposta da função e, quando o trabalho acaba, um
# arquivo .jsonl.out com a resposta de cada linha e um manifesto com a contagem de linhas e de tokens.
#
# Por que o lote: a chamada sob demanda ao Claude Haiku 4.5 tem cota 0 de tokens por dia na conta (dois pedidos de
# aumento abertos em 12/12/2026), e o lote tem cota própria (100 trabalhos ao mesmo tempo, de 100 a 100.000 linhas
# cada) e custa metade. O mínimo de 100 linhas por trabalho é cota fixa da AWS (L-EDFC771A).
#
# Por que uma função fora da VPC: a API do Bedrock fica na internet, e a função do banco mora na rede privada sem NAT.
# A função do lote fica fora da VPC, como o laço do PNCP, e o perfil agentes do Mac a chama com lambda:InvokeFunction.
#
# O teto dos serviços (infra/github/tetos/servicos.json.tftpl) ganhou em 12/12/2026 as duas ações do Bedrock que a
# lista dele não cobria: CreateModelInvocationJob e StopModelInvocationJob (Get e List já entravam). Subir o teto é ato
# do administrador, com o comando da seção "O lote do modelo de linguagem" do infra/github/README.md, antes de esta
# pasta ser publicada. Sem isso a AWS corta as duas ações da função, mesmo com a política abaixo.

variable "modelo_do_lote" {
  description = "O modelo de linguagem do lote, pelo identificador do Bedrock sem o prefixo us. do perfil de inferencia."
  type        = string
  default     = "anthropic.claude-haiku-4-5-20251001-v1:0"
}

locals {
  nome_lote_modelo    = "${var.prefixo}-lote-modelo"
  pasta_lote_entrada  = "modelo/entrada"
  pasta_lote_saida    = "modelo/saida"
  perfil_do_lote      = "us.${var.modelo_do_lote}"
  arn_perfil_do_lote  = "arn:aws:bedrock:${var.regiao}:${local.conta}:inference-profile/${local.perfil_do_lote}"
  arn_modelo_do_lote  = "arn:aws:bedrock:*::foundation-model/${var.modelo_do_lote}"
  arn_trabalhos_lote  = "arn:aws:bedrock:${var.regiao}:${local.conta}:model-invocation-job/*"
  arn_entrada_do_lote = "${aws_s3_bucket.dados.arn}/${local.pasta_lote_entrada}/*"
  arn_saida_do_lote   = "${aws_s3_bucket.dados.arn}/${local.pasta_lote_saida}/*"
}

# ---------- o papel que o Bedrock assume para rodar o lote ----------

# Só o Bedrock desta conta assume o papel, e só para um trabalho em lote desta região (a confiança da documentação da
# AWS, "Create a custom service role for batch inference", lida em 12/12/2026).
data "aws_iam_policy_document" "lote_modelo_bedrock_assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["bedrock.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.conta]
    }

    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = [local.arn_trabalhos_lote]
    }
  }
}

resource "aws_iam_role" "lote_modelo_bedrock" {
  name                 = "${local.nome_lote_modelo}-bedrock"
  assume_role_policy   = data.aws_iam_policy_document.lote_modelo_bedrock_assume.json
  permissions_boundary = local.teto_dos_servicos
}

# O Bedrock lê a entrada, grava a saída e chama o modelo pelo perfil de inferência. O perfil dos Estados Unidos manda
# a chamada para us-east-1, us-east-2 ou us-west-2, e por isso o modelo base entra com a região em branco (*).
data "aws_iam_policy_document" "lote_modelo_bedrock" {
  statement {
    sid       = "LeAEntrada"
    actions   = ["s3:GetObject"]
    resources = [local.arn_entrada_do_lote]
  }

  statement {
    sid       = "GravaASaida"
    actions   = ["s3:PutObject"]
    resources = [local.arn_saida_do_lote]
  }

  # O Bedrock lista o caminho da entrada e o da saída antes de começar. O bucket só guarda dado público e o estado
  # da carga, e a listagem mostra só os nomes dos arquivos.
  statement {
    sid       = "ListaOBucket"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.dados.arn]
  }

  statement {
    sid       = "ChamaOModelo"
    actions   = ["bedrock:InvokeModel"]
    resources = [local.arn_perfil_do_lote, local.arn_modelo_do_lote]
  }
}

resource "aws_iam_role_policy" "lote_modelo_bedrock" {
  name   = "le-a-entrada-chama-o-modelo-grava-a-saida"
  role   = aws_iam_role.lote_modelo_bedrock.id
  policy = data.aws_iam_policy_document.lote_modelo_bedrock.json
}

# ---------- a função que pede o lote (o papel que dispara a passada mensal) ----------

resource "aws_iam_role" "lote_modelo" {
  name                 = local.nome_lote_modelo
  assume_role_policy   = data.aws_iam_policy_document.lambda_assume.json
  permissions_boundary = local.teto_dos_servicos
}

data "aws_iam_policy_document" "lote_modelo" {
  statement {
    sid       = "Log"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.lote_modelo.arn}:*"]
  }

  # A função lê a entrada para contar as linhas e o custo máximo antes de pedir o trabalho, e grava a entrada quando
  # a passada mensal montar o arquivo na nuvem. Da saída ela só lê.
  statement {
    sid       = "EntradaDoLote"
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = [local.arn_entrada_do_lote]
  }

  statement {
    sid       = "SaidaDoLote"
    actions   = ["s3:GetObject"]
    resources = [local.arn_saida_do_lote]
  }

  # Sem a listagem, o S3 responde 403 em vez de NoSuchKey para o arquivo que não existe.
  statement {
    sid       = "Listar"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.dados.arn]
  }

  # O pedido do trabalho confere o perfil de inferência, o modelo base e o próprio trabalho (a política de exemplo da
  # documentação da AWS, "Required permissions for batch inference", lida em 12/12/2026).
  statement {
    sid       = "PedeOLote"
    actions   = ["bedrock:CreateModelInvocationJob"]
    resources = [local.arn_perfil_do_lote, local.arn_modelo_do_lote, local.arn_trabalhos_lote]
  }

  statement {
    sid       = "AcompanhaEParaOLote"
    actions   = ["bedrock:GetModelInvocationJob", "bedrock:StopModelInvocationJob"]
    resources = [local.arn_trabalhos_lote]
  }

  # A lista dos trabalhos não aceita recurso mais estreito que "*".
  statement {
    sid       = "ListaOsLotes"
    actions   = ["bedrock:ListModelInvocationJobs"]
    resources = ["*"]
  }

  # A função entrega ao Bedrock só o papel do lote, e só ao Bedrock.
  statement {
    sid       = "EntregaOPapelDoLote"
    actions   = ["iam:PassRole"]
    resources = [aws_iam_role.lote_modelo_bedrock.arn]

    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["bedrock.amazonaws.com"]
    }
  }
}

resource "aws_iam_role_policy" "lote_modelo" {
  name   = "pede-o-lote-do-modelo"
  role   = aws_iam_role.lote_modelo.id
  policy = data.aws_iam_policy_document.lote_modelo.json
}

resource "aws_cloudwatch_log_group" "lote_modelo" {
  name              = "/aws/lambda/${local.nome_lote_modelo}"
  retention_in_days = var.dias_de_log
}

# A mesma imagem do laço, pela entrada carga_mapa.lote_modelo.handler. A função só pede, acompanha e para o trabalho:
# um minuto basta para ler a entrada de um mês (uns 745 contratos) e mandar o pedido.
resource "aws_lambda_function" "lote_modelo" {
  count         = local.com_laco ? 1 : 0
  function_name = local.nome_lote_modelo
  role          = aws_iam_role.lote_modelo.arn
  package_type  = "Image"
  image_uri     = var.imagem_laco_uri
  architectures = ["arm64"]
  memory_size   = 256
  timeout       = 60

  image_config {
    command = ["carga_mapa.lote_modelo.handler"]
  }

  environment {
    variables = {
      CARGA_BALDE          = aws_s3_bucket.dados.bucket
      CARGA_PAPEL_DO_LOTE  = aws_iam_role.lote_modelo_bedrock.arn
      CARGA_PERFIL_DO_LOTE = local.perfil_do_lote
    }
  }

  depends_on = [aws_cloudwatch_log_group.lote_modelo, aws_iam_role_policy.lote_modelo]
}
