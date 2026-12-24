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
  # O teto é de 10 minutos desde 08/12/2026 (era de 2), para a releitura dos dias incompletos caber na rodada.
  limite_laco_s = min(600, var.intervalo_pncp_minutos * 60 - 10)
  ritmo         = var.intervalo_pncp_minutos == 1 ? "rate(1 minute)" : "rate(${var.intervalo_pncp_minutos} minutes)"
}

# ---------- o arquivo bruto de cada fonte, com a data no caminho ----------

resource "aws_s3_bucket" "dados" {
  bucket = local.balde

  # O bucket guarda o arquivo bruto de cada fonte e o cursor do laço. O Terraform recusa o plano que apaga o bucket,
  # e a trava do workflow de publicação (scripts/aws/trava_destruicao.py) reprova esse plano antes do apply.
  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_public_access_block" "dados" {
  bucket                  = aws_s3_bucket.dados.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# A extração mensal da Receita (receita/mes=<mês>/) sai do bucket depois de var.dias_dos_pedacos_receita dias. A pasta
# tem os pedaços UTF-8 que o contêiner extrai dos zips (utf8/), que são quase todo o volume, e o filtrado e o diagnóstico
# do job do Glue, que o contêiner baixa na mesma rodada e que também sobem para bruto/receita/. Sem a regra, cada mês
# somaria uma pasta nova. A expiração não cobra pedido no S3, e o bucket não tem versionamento, então o objeto expirado
# sai de vez.
# O arquivo bruto da Receita (bruto/receita/dt=<dia>/) sai no mesmo prazo, pela segunda regra. Ele guarda os zips de até
# 200 MB (os de Empresas e o Municipios), o filtrado e o diagnóstico de cada rodada. A rodada de 16/11/2026 deixou ali
# 0,82 GB de zips de Empresas que nenhuma regra apagava.
resource "aws_s3_bucket_lifecycle_configuration" "dados" {
  bucket = aws_s3_bucket.dados.id

  rule {
    id     = "apaga-a-extracao-mensal-da-receita"
    status = "Enabled"

    filter {
      prefix = "receita/mes="
    }

    expiration {
      days = var.dias_dos_pedacos_receita
    }
  }

  rule {
    id     = "apaga-o-bruto-da-receita"
    status = "Enabled"

    filter {
      prefix = "bruto/receita/"
    }

    expiration {
      days = var.dias_dos_pedacos_receita
    }
  }

  # O depósito dos textos de editais de outros órgãos (contato/deposito_de_um_dia.py, Decisão 149 de 23/12/2026). A pasta só tem cópia do que
  # está no portal nacional. O S3 apaga na meia-noite (UTC) depois de 1 dia, e a função já não usa o que passou de 24 horas.
  rule {
    id     = "apaga-os-textos-de-fora-depois-de-1-dia"
    status = "Enabled"

    filter {
      prefix = "textos_de_fora/"
    }

    expiration {
      days = 1
    }
  }

  # Se cada compra de outro órgão já consultada tem o documento que o sistema abre (contato/deposito_de_um_dia.py, Decisão 203 de 23/12/2026).
  rule {
    id     = "apaga-o-que-se-viu-dos-editais-de-fora-depois-de-30-dias"
    status = "Enabled"

    filter {
      prefix = "editais_vistos/"
    }

    expiration {
      days = 30
    }
  }
}

# ---------- as imagens Docker ----------

resource "aws_ecr_repository" "imagem" {
  for_each             = toset(["laco", "fontes", "sentido"]) # sentido: o modelo aberto da busca (Decisão 118)
  name                 = "${var.prefixo}-${each.key}"
  image_tag_mutability = "IMMUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }
}

# Só as 10 imagens mais novas de cada repositório ficam, e a 11ª mais antiga expira (16/11/2026, antes eram 3). A
# regra conta só a imagem com etiqueta (0.1.4, 0.5.4), porque o docker buildx grava cada versão como um índice com
# etiqueta e duas partes sem etiqueta (a imagem arm64 e o atestado), e com tagStatus any as partes contavam como imagem.
# A segunda regra apaga a parte sem etiqueta um dia depois do envio. O ECR não apaga a parte que um índice ainda cita
# ("If an image is referenced by a manifest list, it cannot be expired or archived without the manifest list being
# deleted or archived first", docs.aws.amazon.com/AmazonECR/latest/userguide/LifecyclePolicies.html, lida em
# 16/11/2026), então ela só leva as partes de uma versão que já expirou. O ECR cobra US$ 0,10 por GB por mês, e 10
# imagens de uns 190 MB custam perto de US$ 0,19 por mês em cada repositório. O repositório sentido guarda só 3, porque
# a imagem dele leva o modelo dentro e tem mais de 1 GB.
resource "aws_ecr_lifecycle_policy" "imagem" {
  for_each   = aws_ecr_repository.imagem
  repository = each.value.name
  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "guarda as ${each.key == "sentido" ? 3 : 10} imagens mais novas"
        selection    = { tagStatus = "tagged", tagPatternList = ["*"], countType = "imageCountMoreThan", countNumber = each.key == "sentido" ? 3 : 10 }
        action       = { type = "expire" }
      },
      {
        rulePriority = 2
        description  = "apaga a parte sem etiqueta um dia depois do envio"
        selection    = { tagStatus = "untagged", countType = "sinceImagePushed", countUnit = "days", countNumber = 1 }
        action       = { type = "expire" }
      },
    ]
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

# O teto de permissão dos papéis da carga (permissions boundary), criado pelo administrador no infra/github/teto.tf.
# Todo papel carga-mapa-* leva este teto: a publicação é recusada pela AWS quando escreve política num papel sem ele.
locals {
  teto_dos_servicos = "arn:aws:iam::${local.conta}:policy/captacao-teto-dos-servicos"
}
