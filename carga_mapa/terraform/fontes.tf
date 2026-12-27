# A varredura das fontes e os dois fluxos do Airflow. Entrada: o relógio do próprio fluxo (06:00 de Brasília todo dia,
# e o dia var.dia_mensal de cada mês). O que acontece: o Airflow sem servidor (MWAA Serverless) lê o YAML do S3 e
# sobe um contêiner no Fargate por fonte, na ordem que a carga pede, e depois o dbt. Saída: o bruto de cada fonte no
# S3 com a data, as linhas no Postgres e as tabelas derivadas. O contêiner roda na VPC padrão com IP público, que dá
# a internet para baixar a fonte e o caminho de rede até o RDS, sem NAT. Só nasce com a imagem da varredura no ECR.

data "aws_vpc" "padrao" {
  default = true
}

data "aws_subnets" "padrao" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.padrao.id]
  }

  filter {
    name   = "default-for-az"
    values = ["true"]
  }
}

data "aws_security_group" "banco" {
  name   = var.nome_sg_banco
  vpc_id = data.aws_vpc.padrao.id
}

locals {
  arn_banco_url = "arn:aws:ssm:${var.regiao}:${local.conta}:parameter${var.parametro_banco_url}"
  nome_fontes   = "${var.prefixo}-fontes"
  # A chave tcemg e o nome do arquivo dela são de quando a carga lia uma fonte só. Eles ficam porque o YAML já está no
  # S3 e no estado, e trocar qualquer um dos dois apagaria o objeto, o que a trava da publicação recusa.
  fluxos = {
    diario = "carga_diaria.yaml.tftpl"
    mensal = "carga_mensal.yaml.tftpl"
    tcemg  = "carga_tce_mg.yaml.tftpl"
  }
}

resource "aws_cloudwatch_log_group" "fontes" {
  name              = "/ecs/${local.nome_fontes}"
  retention_in_days = var.dias_de_log
}

resource "aws_cloudwatch_log_group" "fluxos" {
  name              = "/aws/mwaa-serverless/${var.prefixo}"
  retention_in_days = var.dias_de_log
}

resource "aws_ecs_cluster" "carga" {
  name = var.prefixo
}

# ---------- a rede do contêiner ----------

resource "aws_security_group" "fontes" {
  name        = local.nome_fontes
  description = "Conteiner da varredura: sai para a internet e para o banco, e nao recebe nada"
  vpc_id      = data.aws_vpc.padrao.id
}

resource "aws_vpc_security_group_egress_rule" "fontes_sai" {
  security_group_id = aws_security_group.fontes.id
  description       = "Saida para as fontes publicas, o S3 e o ECR"
  ip_protocol       = "-1"
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_ingress_rule" "banco_recebe_fontes" {
  security_group_id            = data.aws_security_group.banco.id
  description                  = "Postgres para o conteiner da varredura"
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
  referenced_security_group_id = aws_security_group.fontes.id
}

# ---------- os papéis do contêiner ----------

data "aws_iam_policy_document" "ecs_assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

# O papel de execução é o do agente do ECS: puxa a imagem, escreve o log e entrega a URL do banco ao contêiner.
resource "aws_iam_role" "fontes_execucao" {
  name                 = "${local.nome_fontes}-execucao"
  assume_role_policy   = data.aws_iam_policy_document.ecs_assume.json
  permissions_boundary = local.teto_dos_servicos
}

resource "aws_iam_role_policy_attachment" "fontes_execucao" {
  role       = aws_iam_role.fontes_execucao.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy" "fontes_segredo" {
  name = "le-a-url-do-banco"
  role = aws_iam_role.fontes_execucao.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "ssm:GetParameters"
      Resource = local.arn_banco_url
    }]
  })
}

# O papel da tarefa é o do código: escreve o bruto no bucket e, na Receita, sobe os CSVs extraídos, roda o job do Glue
# e baixa o filtrado.
resource "aws_iam_role" "fontes_tarefa" {
  name                 = "${local.nome_fontes}-tarefa"
  assume_role_policy   = data.aws_iam_policy_document.ecs_assume.json
  permissions_boundary = local.teto_dos_servicos
}

resource "aws_iam_role_policy" "fontes_tarefa" {
  name = "escreve-o-bruto"
  role = aws_iam_role.fontes_tarefa.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = "${aws_s3_bucket.dados.arn}/bruto/*"
      },
      {
        # O arquivo da busca de compras de outros órgãos (contato/montagem_do_indice_de_fora.py), que apaga as versões velhas dele.
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
        Resource = "${aws_s3_bucket.dados.arn}/indice_de_fora/*"
      },
      {
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = aws_s3_bucket.dados.arn
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
        Resource = "${aws_s3_bucket.dados.arn}/receita/*"
      },
      {
        Effect   = "Allow"
        Action   = ["glue:StartJobRun", "glue:GetJobRun"]
        Resource = "arn:aws:glue:${var.regiao}:${local.conta}:job/${local.nome_glue}"
      },
      {
        # O aviso do Mac há dias sem entrar no site de uma fonte fechada (contato/jobs/carga_fonte_fechada.py), só neste
        # barramento.
        Effect   = "Allow"
        Action   = "events:PutEvents"
        Resource = aws_cloudwatch_event_bus.captacao.arn
      },
      {
        # A chegada diária dos preços das compras concluídas (contato/jobs/chegada_dos_precos.py), só pela função do banco do sistema de compras.
        Effect   = "Allow"
        Action   = "lambda:InvokeFunction"
        Resource = "arn:aws:lambda:${var.regiao}:${local.conta}:function:${local.nome_compras_banco}"
      }
    ]
  })
}

resource "aws_ecs_task_definition" "fontes" {
  count                    = local.com_fontes ? 1 : 0
  family                   = local.nome_fontes
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 1024
  memory                   = 2048
  execution_role_arn       = aws_iam_role.fontes_execucao.arn
  task_role_arn            = aws_iam_role.fontes_tarefa.arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "ARM64"
  }

  container_definitions = jsonencode([{
    name      = "fontes"
    image     = var.imagem_fontes_uri
    essential = true
    # Toda execução passa o comando dela (os fluxos e o run-task à mão). Sem comando, a tarefa só mostra a ajuda.
    command = ["python", "-m", "carga_mapa.fontes", "--help"]
    environment = [
      { name = "CONTATO_INSTANCIA", value = "venda" },
      # A URL do Parameter Store é a do usuário restrito, que não cria tabela: o job abre sem bootstrap e sem migração.
      { name = "CONTATO_BANCO_RESTRITO", value = "1" },
      { name = "CARGA_BALDE", value = aws_s3_bucket.dados.bucket },
      { name = "CARGA_BARRAMENTO", value = aws_cloudwatch_event_bus.captacao.name },
      { name = "CARGA_DBT_PASTA", value = "/app/dbt" },
      { name = "CARGA_GLUE_JOB", value = local.nome_glue },
      # O código do link público da Receita, que o download dos zips pede. Até a revisão 6 a tarefa não tinha esta
      # variável, e a Receita só rodava à mão, com o código passado na execução.
      { name = "CONTATO_RECEITA_COMPARTILHAMENTO", value = var.receita_compartilhamento }
    ]
    secrets = [
      { name = "CONTATO_VENDA_BANCO_URL", valueFrom = local.arn_banco_url }
    ]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.fontes.name
        awslogs-region        = var.regiao
        awslogs-stream-prefix = "fontes"
      }
    }
  }])
}

# ---------- os fluxos do Airflow sem servidor ----------

data "aws_iam_policy_document" "fluxo_assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["airflow-serverless.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.conta]
    }
  }
}

resource "aws_iam_role" "fluxo" {
  count                = local.com_fontes ? 1 : 0
  name                 = "${var.prefixo}-fluxo"
  assume_role_policy   = data.aws_iam_policy_document.fluxo_assume.json
  permissions_boundary = local.teto_dos_servicos
}

data "aws_iam_policy_document" "fluxo" {
  count = local.com_fontes ? 1 : 0

  statement {
    sid       = "Log"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams", "logs:GetLogEvents"]
    resources = ["${aws_cloudwatch_log_group.fluxos.arn}:*", "${aws_cloudwatch_log_group.fontes.arn}:*"]
  }

  statement {
    sid       = "Definicao"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.dados.arn}/fluxos/*"]
  }

  statement {
    sid       = "ListarDefinicao"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.dados.arn]
  }

  statement {
    sid       = "SobeOConteiner"
    actions   = ["ecs:RunTask"]
    resources = ["arn:aws:ecs:${var.regiao}:${local.conta}:task-definition/${local.nome_fontes}:*"]
  }

  statement {
    sid       = "AcompanhaOConteiner"
    actions   = ["ecs:DescribeTasks", "ecs:StopTask"]
    resources = ["arn:aws:ecs:${var.regiao}:${local.conta}:task/${aws_ecs_cluster.carga.name}/*"]
  }

  statement {
    sid       = "EntregaOsPapeis"
    actions   = ["iam:PassRole"]
    resources = [aws_iam_role.fontes_execucao.arn, aws_iam_role.fontes_tarefa.arn]

    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["ecs-tasks.amazonaws.com"]
    }
  }

  statement {
    sid       = "ChamaAReserva"
    actions   = ["lambda:InvokeFunction"]
    resources = ["arn:aws:lambda:${var.regiao}:${local.conta}:function:${local.nome_reserva}"]
  }
}

resource "aws_iam_role_policy" "fluxo" {
  count  = local.com_fontes ? 1 : 0
  name   = "fluxo"
  role   = aws_iam_role.fluxo[0].id
  policy = data.aws_iam_policy_document.fluxo[0].json
}

locals {
  definicao_fluxo = {
    for nome, arquivo in local.fluxos : nome => templatefile("${path.module}/../fluxos/${arquivo}", {
      cluster       = aws_ecs_cluster.carga.name
      tarefa        = local.nome_fontes
      subredes_json = jsonencode(data.aws_subnets.padrao.ids)
      grupo         = aws_security_group.fontes.id
      reserva       = local.nome_reserva
      hora_utc      = var.hora_diaria_utc
      dia_mensal    = var.dia_mensal
      teto_receita  = "${var.teto_receita_horas}h"
      teto_tse      = "${var.teto_tse_horas}h"
      hora_fechadas = var.hora_fontes_fechadas_utc
      teto_fechadas = "${var.teto_fontes_fechadas_horas}h"
      # A chegada diária dos preços das compras concluídas (contato/jobs/chegada_dos_precos.py) roda no mesmo contêiner, depois da carga.
      funcao_dos_precos = local.nome_compras_banco
    })
  }
}

resource "aws_s3_object" "fluxo" {
  for_each     = local.com_fontes ? local.fluxos : {}
  bucket       = aws_s3_bucket.dados.id
  key          = "fluxos/${trimsuffix(each.value, ".tftpl")}"
  content_type = "application/yaml"
  content      = local.definicao_fluxo[each.key]
}

# O serviço guarda uma cópia do YAML quando o fluxo é criado ou atualizado, e mudar só o arquivo no S3 não muda o fluxo.
# O resumo MD5 do YAML na descrição faz o Terraform atualizar o fluxo sempre que o YAML muda, e a atualização
# (UpdateWorkflow) lê o arquivo do S3 de novo e cria uma versão nova do fluxo, com o mesmo ARN.
# O fluxo das fontes fechadas (a chave tcemg) só nasce com var.fluxo_fontes_fechadas_ligado = true, e nasce com o nome
# carga-mapa-fontes-fechadas, porque ele carrega qualquer fonte fechada. O YAML dele no S3 (aws_s3_object.fluxo)
# continua sendo gravado, porque já existe no estado e sair do for_each dele seria uma destruição.
resource "awscc_mwaaserverless_workflow" "fluxo" {
  for_each    = local.com_fontes ? { for nome, arquivo in local.fluxos : nome => arquivo if nome != "tcemg" || var.fluxo_fontes_fechadas_ligado } : {}
  name        = "${var.prefixo}-${each.key == "tcemg" ? "fontes-fechadas" : each.key}"
  description = "Carga do mapa publico, fluxo ${each.key}, definicao ${substr(md5(local.definicao_fluxo[each.key]), 0, 12)}"
  role_arn    = aws_iam_role.fluxo[0].arn

  definition_s3_location = {
    bucket     = aws_s3_bucket.dados.id
    object_key = aws_s3_object.fluxo[each.key].key
  }

  logging_configuration = {
    log_group_name = aws_cloudwatch_log_group.fluxos.name
  }

  depends_on = [aws_iam_role_policy.fluxo, aws_ecs_task_definition.fontes]
}
