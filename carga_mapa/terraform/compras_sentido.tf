# A função do modelo aberto da busca por sentido (Decisão 118 do Ramon, 22/12/2026, 17:37:57: "118: sim.").
# Entrada: a imagem da pasta carga_mapa/sentido, montada pela publicação com o modelo intfloat/multilingual-e5-base dentro.
# O que acontece: a tela (o pedido) e a cópia noturna (as compras de Contagem) mandam textos, e a função devolve o vetor de sentido de
# cada um. Ela não abre banco, não lê segredo e não chama nada: o papel dela só grava o próprio log.
# Saída: a função carga-mapa-compras-sentido, o papel e o grupo de log. O toque de 5 em 5 minutos (compras_toque.tf) a mantém acordada.

locals {
  nome_compras_sentido = "${var.prefixo}-compras-sentido"
  # O ARN sai do nome fixo, para as políticas da tela e da cópia não dependerem do recurso.
  arn_compras_sentido = "arn:aws:lambda:${var.regiao}:${local.conta}:function:${local.nome_compras_sentido}"
}

data "aws_iam_policy_document" "compras_sentido" {
  statement {
    sid       = "Log"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.compras_sentido.arn}:*"]
  }
}

resource "aws_iam_role" "compras_sentido" {
  name                 = local.nome_compras_sentido
  assume_role_policy   = data.aws_iam_policy_document.lambda_assume.json
  permissions_boundary = local.teto_dos_servicos
}

resource "aws_iam_role_policy" "compras_sentido" {
  name   = "grava-o-proprio-log"
  role   = aws_iam_role.compras_sentido.id
  policy = data.aws_iam_policy_document.compras_sentido.json
}

resource "aws_cloudwatch_log_group" "compras_sentido" {
  name              = "/aws/lambda/${local.nome_compras_sentido}"
  retention_in_days = var.dias_de_log
}

resource "aws_lambda_function" "compras_sentido" {
  function_name = local.nome_compras_sentido
  role          = aws_iam_role.compras_sentido.arn
  package_type  = "Image"
  image_uri     = var.imagem_sentido_uri
  architectures = ["arm64"]
  memory_size   = 2560 # com os pesos lidos inteiros, o lote mais pesado foi a 2.235 MB (Decisão 241, 24/12/2026). MEMORIA_DA_FUNCAO_GB, em contato/vetor_de_sentido.py, usa este valor
  timeout       = 120  # a partida que passa dos 10 s do init é refeita dentro deste tempo

  depends_on = [aws_cloudwatch_log_group.compras_sentido, aws_iam_role_policy.compras_sentido]
}
