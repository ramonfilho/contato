# Entrada: a conta e a região do provedor. Saída: o bucket do arquivo bruto, os dois repositórios de imagem, o
# barramento do evento compra.aberta e os grupos de log. Tudo aqui cobra por uso e custa zero parado, menos o alarme.

data "aws_caller_identity" "conta" {}

locals {
  conta        = data.aws_caller_identity.conta.account_id
  balde        = "${var.prefixo}-${local.conta}"
  nome_laco    = "${var.prefixo}-laco-pncp"
  nome_reserva = "${var.prefixo}-reserva-pncp"
  com_laco     = var.imagem_laco_uri != ""
  com_fontes   = var.imagem_fontes_uri != ""
  # O tempo máximo do laço fica 10 s abaixo do intervalo, para duas rodadas nunca andarem juntas com o mesmo cursor.
  limite_laco_s = min(120, var.intervalo_pncp_minutos * 60 - 10)
  ritmo         = var.intervalo_pncp_minutos == 1 ? "rate(1 minute)" : "rate(${var.intervalo_pncp_minutos} minutes)"
}

# ---------- o arquivo bruto de cada fonte, com a data no caminho ----------

resource "aws_s3_bucket" "dados" {
  bucket = local.balde
}

resource "aws_s3_bucket_public_access_block" "dados" {
  bucket                  = aws_s3_bucket.dados.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# ---------- as imagens Docker ----------

resource "aws_ecr_repository" "imagem" {
  for_each             = toset(["laco", "fontes"])
  name                 = "${var.prefixo}-${each.key}"
  image_tag_mutability = "IMMUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }
}

# Só as 3 imagens mais novas ficam, porque o ECR cobra US$ 0,10 por GB por mês.
resource "aws_ecr_lifecycle_policy" "imagem" {
  for_each   = aws_ecr_repository.imagem
  repository = each.value.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "guarda as 3 imagens mais novas"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 3 }
      action       = { type = "expire" }
    }]
  })
}

# ---------- o barramento e o evento compra.aberta ----------

resource "aws_cloudwatch_event_bus" "captacao" {
  name = var.prefixo
}

resource "aws_cloudwatch_log_group" "eventos" {
  name              = "/aws/events/${var.prefixo}/compra-aberta"
  retention_in_days = var.dias_de_log
}

# Todo compra.aberta cai neste log até o alerta da tarefa 16 pendurar o alvo dele na mesma regra.
resource "aws_cloudwatch_event_rule" "compra_aberta" {
  name           = "${var.prefixo}-compra-aberta"
  event_bus_name = aws_cloudwatch_event_bus.captacao.name
  event_pattern = jsonencode({
    source      = ["bringdata.carga_mapa"]
    detail-type = ["compra.aberta"]
  })
}

resource "aws_cloudwatch_event_target" "compra_aberta_log" {
  rule           = aws_cloudwatch_event_rule.compra_aberta.name
  event_bus_name = aws_cloudwatch_event_bus.captacao.name
  arn            = aws_cloudwatch_log_group.eventos.arn
}

data "aws_iam_policy_document" "eventos_no_log" {
  statement {
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.eventos.arn}:*"]

    principals {
      type        = "Service"
      identifiers = ["events.amazonaws.com", "delivery.logs.amazonaws.com"]
    }
  }
}

resource "aws_cloudwatch_log_resource_policy" "eventos_no_log" {
  policy_name     = "${var.prefixo}-eventos-no-log"
  policy_document = data.aws_iam_policy_document.eventos_no_log.json
}
