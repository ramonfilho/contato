# O filtro da Receita no Glue. Entrada: os CSVs que o contêiner da varredura extraiu dos zips para
# s3://<balde>/receita/mes=<mês>/utf8/. O que acontece: o job Spark (carga_mapa/receita_spark.py, mandado para o S3 por
# este arquivo) lê as 27 UFs numa passada só, com 2 trabalhadores G.1X (o mínimo, 2 DPU). Saída: o filtrado de cada UF em
# s3://<balde>/receita/mes=<mês>/filtrado/, que o contêiner baixa para a carga. Aplicado em 13/11/2026 às 17:58, com
# -target nos 6 recursos deste arquivo e o perfil ramon-admin.
# Custo: US$ 0,308 por DPU-hora no Glue 6.0 (lista de preços da AWS para us-east-1, lida em 13/11/2026), uma rodada
# por mês com 2 DPU de 10 a 60 minutos (estimativa para a base inteira), de US$ 0,10 a 0,62 por mês. A rodada da
# amostra de 31.163 linhas, em 13/11/2026, cobrou 108 segundos de 2 DPU, uns US$ 0,02.

locals {
  nome_glue    = "${var.prefixo}-receita"
  script_glue  = "${path.module}/../receita_spark.py"
  prefixo_dado = "${aws_s3_bucket.dados.arn}/receita/*"
}

resource "aws_s3_object" "receita_spark" {
  bucket = aws_s3_bucket.dados.id
  key    = "glue/receita_spark.py"
  source = local.script_glue
  etag   = filemd5(local.script_glue)
}

resource "aws_cloudwatch_log_group" "glue" {
  name              = "/aws-glue/jobs/${local.nome_glue}"
  retention_in_days = var.dias_de_log
}

data "aws_iam_policy_document" "glue_assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["glue.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.conta]
    }
  }
}

resource "aws_iam_role" "glue" {
  name                 = "${local.nome_glue}-glue"
  assume_role_policy   = data.aws_iam_policy_document.glue_assume.json
  permissions_boundary = local.teto_dos_servicos
}

# A política gerenciada do serviço dá o log em /aws-glue/* e o que o Glue usa para subir o job.
resource "aws_iam_role_policy_attachment" "glue_servico" {
  role       = aws_iam_role.glue.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSGlueServiceRole"
}

# O código do job só lê o script e a pasta receita/, e só escreve nela.
resource "aws_iam_role_policy" "glue_dados" {
  name = "le-e-grava-a-receita"
  role = aws_iam_role.glue.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = local.prefixo_dado
      },
      {
        Effect   = "Allow"
        Action   = "s3:GetObject"
        Resource = "${aws_s3_bucket.dados.arn}/glue/*"
      },
      {
        Effect    = "Allow"
        Action    = "s3:ListBucket"
        Resource  = aws_s3_bucket.dados.arn
        Condition = { StringLike = { "s3:prefix" = ["receita/*", "glue/*"] } }
      }
    ]
  })
}

resource "aws_glue_job" "receita" {
  name              = local.nome_glue
  description       = "Filtro da Receita (orgaos no CNAE 8411600), 27 UFs numa passada"
  role_arn          = aws_iam_role.glue.arn
  glue_version      = var.glue_versao
  worker_type       = "G.1X"
  number_of_workers = var.glue_trabalhadores
  execution_class   = var.glue_classe
  timeout           = var.glue_teto_minutos
  max_retries       = 0

  command {
    name            = "glueetl"
    script_location = "s3://${aws_s3_bucket.dados.bucket}/${aws_s3_object.receita_spark.key}"
    python_version  = "3"
  }

  # A entrada e a saída (--entrada e --saida, com o mês no caminho) e as UFs vão em cada execução
  # (carga_mapa/receita_nuvem.py), e o job recusa rodar sem a entrada e a saída.
  default_arguments = {
    "--job-language"                     = "python"
    "--enable-continuous-cloudwatch-log" = "true"
    "--continuous-log-logGroup"          = aws_cloudwatch_log_group.glue.name
  }

  execution_property {
    max_concurrent_runs = 1
  }
}
