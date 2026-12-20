# A leitura de imagem dos documentos das compras do piloto (19/12/2026): o PDF escaneado, o maior que 20 MiB e o de fonte
# quebrada, que a função dos leitores (compras_leitor.tf, 900 s e 256 MB, sem OCR) põe na fila do banco do piloto.
# Entrada: a fila leitura_de_imagem_do_documento (migração 0023), lida pela carga-mapa-compras-banco. O que acontece: um contêiner
# no Fargate, com a mesma imagem da varredura (carga_mapa/Dockerfile, alvo fontes, que ganhou o tesseract com o idioma por), roda
# python -m contato.leitura_de_imagem uma vez por dia às 06:30, depois da leitura dos documentos (05:30). Ele baixa cada arquivo do
# portal, tira o texto pelo pdftotext e pelo OCR e manda ao banco, que só guarda o texto bom. Saída: o texto na busca da tela e o
# resultado de cada arquivo na fila.
# A CHAVE: var.leitura_de_imagem_ligada nasceu false e virou true em 19/12/2026, por ordem do Ramon (a "Decisão 25, sim." de 19/12/2026
# às 17:12, no registro de decisões, entrada 1143: a leitura de imagem é ligada na nuvem, com teto por dia). Desligada, o relógio fica
# DISABLED e o contêiner, se alguém o rodar à mão, sai sem baixar nada (LEITURA_DE_IMAGEM_LIGADA=0). Para desligar, uma PR que troca o
# padrão para false.
# A rede: a mesma do contêiner da varredura (VPC padrão, IP público, o grupo de segurança fontes, que só tem saída). A publicação
# não cria grupo de segurança (o teto dela só tem ec2:Describe*), e o contêiner não fala com banco nenhum: grava pela função do
# banco do piloto, como a função dos leitores. O papel de execução é o da varredura (puxa a imagem e escreve o log). O papel da
# tarefa é novo e só chama a carga-mapa-compras-banco. O relógio usa o papel compras_relogio, que ganhou uma segunda política
# (sobe esta tarefa e entrega os dois papéis só ao ECS).

locals {
  nome_leitura_de_imagem = "${var.prefixo}-compras-leitura-imagem"
}

variable "leitura_de_imagem_ligada" {
  description = "Liga a leitura de imagem dos documentos das compras (o OCR no Fargate). Ligada em 19/12/2026 por ordem do Ramon, com o teto de 55 minutos e de 1.500 páginas por rodada."
  type        = bool
  default     = true
}

variable "horario_leitura_de_imagem" {
  description = "O relógio diário da leitura de imagem, na hora de Brasília, uma hora depois da leitura dos documentos (05:30), que enche a fila."
  type        = string
  default     = "cron(30 6 * * ? *)"
}

variable "leitura_de_imagem_tempo_s" {
  description = "O tempo máximo de uma rodada da leitura de imagem, em segundos. É o teto do custo do dia: 3300 s de 1 vCPU e 2 GB custam uns 3,6 centavos de dólar."
  type        = number
  default     = 3300
}

variable "leitura_de_imagem_teto_de_paginas" {
  description = "O máximo de páginas que passam pelo OCR numa rodada. O atraso de 2026 cabe em duas rodadas."
  type        = number
  default     = 1500
}

resource "aws_cloudwatch_log_group" "leitura_de_imagem" {
  name              = "/ecs/${local.nome_leitura_de_imagem}"
  retention_in_days = var.dias_de_log
}

data "aws_iam_policy_document" "leitura_de_imagem" {
  statement {
    sid       = "ChamaOBancoDoPiloto"
    actions   = ["lambda:InvokeFunction"]
    resources = ["arn:aws:lambda:${var.regiao}:${local.conta}:function:${local.nome_compras_banco}"]
  }
}

resource "aws_iam_role" "leitura_de_imagem" {
  name                 = local.nome_leitura_de_imagem
  assume_role_policy   = data.aws_iam_policy_document.ecs_assume.json
  permissions_boundary = local.teto_dos_servicos
}

resource "aws_iam_role_policy" "leitura_de_imagem" {
  name   = "chama-o-banco-do-piloto"
  role   = aws_iam_role.leitura_de_imagem.id
  policy = data.aws_iam_policy_document.leitura_de_imagem.json
}

resource "aws_ecs_task_definition" "leitura_de_imagem" {
  count                    = local.com_fontes ? 1 : 0
  family                   = local.nome_leitura_de_imagem
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 1024 # o OCR roda uma página por vez, num núcleo só (OMP_THREAD_LIMIT=1)
  memory                   = 2048 # o menor par do Fargate com 1 vCPU, e o arquivo vai até 100 MiB
  execution_role_arn       = aws_iam_role.fontes_execucao.arn
  task_role_arn            = aws_iam_role.leitura_de_imagem.arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "ARM64"
  }

  container_definitions = jsonencode([{
    name      = "leitura-de-imagem"
    image     = var.imagem_fontes_uri
    essential = true
    command   = ["python", "-m", "contato.leitura_de_imagem"]
    environment = [
      { name = "CONTATO_INSTANCIA", value = "compras" },
      { name = "AWS_REGION", value = var.regiao },
      { name = "LEITURA_DE_IMAGEM_LIGADA", value = var.leitura_de_imagem_ligada ? "1" : "0" },
      { name = "LEITURA_DE_IMAGEM_TEMPO_S", value = tostring(var.leitura_de_imagem_tempo_s) },
      { name = "LEITURA_DE_IMAGEM_TETO_PAGINAS", value = tostring(var.leitura_de_imagem_teto_de_paginas) }
    ]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.leitura_de_imagem.name
        awslogs-region        = var.regiao
        awslogs-stream-prefix = "leitura"
      }
    }
  }])
}

# A segunda política do papel do relógio: subir a tarefa da leitura de imagem e entregar a ela os dois papéis, só ao ECS.
resource "aws_iam_role_policy" "compras_relogio_leitura_de_imagem" {
  name = "sobe-a-leitura-de-imagem"
  role = aws_iam_role.compras_relogio.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "ecs:RunTask"
        Resource = "arn:aws:ecs:${var.regiao}:${local.conta}:task-definition/${local.nome_leitura_de_imagem}:*"
      },
      {
        Effect    = "Allow"
        Action    = "iam:PassRole"
        Resource  = [aws_iam_role.fontes_execucao.arn, aws_iam_role.leitura_de_imagem.arn]
        Condition = { StringEquals = { "iam:PassedToService" = "ecs-tasks.amazonaws.com" } }
      }
    ]
  })
}

resource "aws_scheduler_schedule" "compras_leitura_de_imagem" {
  count                        = local.com_fontes ? 1 : 0
  name                         = local.nome_leitura_de_imagem
  description                  = "Lê pelo OCR os documentos das compras que a função dos leitores pôs na fila (escaneado, grande, fonte quebrada). Desligado até o Ramon ver o custo."
  schedule_expression          = var.horario_leitura_de_imagem
  schedule_expression_timezone = "America/Sao_Paulo"
  state                        = var.leitura_de_imagem_ligada ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_ecs_cluster.carga.arn
    role_arn = aws_iam_role.compras_relogio.arn

    ecs_parameters {
      task_definition_arn = aws_ecs_task_definition.leitura_de_imagem[0].arn
      launch_type         = "FARGATE"
      task_count          = 1

      network_configuration {
        subnets          = data.aws_subnets.padrao.ids
        security_groups  = [aws_security_group.fontes.id]
        assign_public_ip = true
      }
    }

    retry_policy {
      maximum_retry_attempts = 0
    }
  }

  depends_on = [aws_iam_role_policy.compras_relogio_leitura_de_imagem]
}
