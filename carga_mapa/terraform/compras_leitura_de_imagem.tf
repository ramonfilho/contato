# O leitor único da noite (item 0.1.15, 20/12/2026), que carrega a leitura de imagem dos documentos das compras do piloto (19/12/2026):
# o PDF escaneado, o maior que 20 MiB e o de fonte quebrada, que a leitura dos arquivos põe na fila do banco do piloto.
# Entrada: o relógio das 00:30 de Brasília. O contêiner no Fargate, com a mesma imagem da varredura (carga_mapa/Dockerfile, alvo
# fontes, que ganhou o tesseract com o idioma por), roda python -m contato.leitor_da_noite. O que acontece, dentro de um tempo só
# (leitor_da_noite_tempo_s): 1- lê os arquivos das compras de Contagem (o que a função dos leitores fazia às 05:30, que perdeu esse
# relógio) e 2- faz a leitura de imagem: baixa cada
# arquivo da fila leitura_de_imagem_do_documento (migração 0023), tira o texto pelo pdftotext e pelo OCR e manda ao banco, que só
# guarda o texto bom. Saída: o texto na busca da tela e o resultado de cada arquivo na fila.
# A CHAVE: var.leitura_de_imagem_ligada nasceu false e virou true em 19/12/2026, por ordem do Ramon (a "Decisão 25, sim." de 19/12/2026
# às 17:12, no registro de decisões, entrada 1143: a leitura de imagem é ligada na nuvem, com teto por dia). Desligada, o relógio fica
# DISABLED e o contêiner, se alguém o rodar à mão, sai sem baixar nada (LEITURA_DE_IMAGEM_LIGADA=0). Para desligar, uma PR que troca o
# padrão para false.
# A rede: a mesma do contêiner da varredura (VPC padrão, IP público, o grupo de segurança fontes, que só tem saída). A publicação
# não cria grupo de segurança (o teto dela só tem ec2:Describe*), e o contêiner não fala com banco nenhum: grava pela função do
# banco do piloto, como a função dos leitores. O papel de execução é o da varredura (puxa a imagem e escreve o log). O papel da
# tarefa chama a carga-mapa-compras-banco e, desde 22/12/2026, lê e escreve só o prefixo atualizacao_das_fontes/ do balde. O relógio usa o papel compras_relogio, que ganhou uma segunda política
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
  description = "O relógio diário do leitor único da noite (arquivos e leitura de imagem), na hora de Brasília, às 00:30. A função dos leitores perdeu o relógio das 05:30 dos documentos."
  type        = string
  default     = "cron(30 0 * * ? *)"
}

variable "leitor_da_noite_ligado" {
  description = "Liga o relógio das 00:30 e a leitura dos arquivos das compras. A leitura de imagem tem a chave dela (leitura_de_imagem_ligada)."
  type        = bool
  default     = true
}

# A atualização das fontes (22/12/2026): os decretos de Contagem (item 0.1.7) e as decisões dos tribunais (item 0.1.11) rodam dentro
# do leitor da noite, como etapa 0, pelas Decisões 97 e 98 do Ramon ("Decisão 97 roda dentro da leitura da meia-noite e meia." e
# "Decisão 98, também dentro da leitura da meia-noite e meia."). O estado delas (a base dos decretos, o dia lido do diário e o ETag do
# CSV do TCU) mora em s3://<balde>/atualizacao_das_fontes/estado.tar.gz, e só esse prefixo é lido e escrito pelo papel da tarefa.
variable "atualizacao_das_fontes_ligada" {
  description = "Liga a etapa 0 do leitor da noite: decretos de Contagem a cada 30 dias e pelo botão, e as decisões novas do TCE-MG e do TCU toda noite (contato/atualizacao_da_noite.py)."
  type        = bool
  default     = true
}

variable "classificacao_das_decisoes" {
  description = "Como as decisões novas dos tribunais são classificadas (contato/classificador_das_decisoes.py, Decisões 101 e 120): desligada, regra ou regra_e_par. No par, o Haiku 5.5 e o Sonnet 5.5 leem a decisão que a regra não rotula, e o rótulo só vale quando os dois concordam (custo medido em 23/12/2026: US$ 0,0022 por decisão)."
  type        = string
  default     = "regra_e_par"

  validation {
    condition     = contains(["desligada", "regra", "regra_e_par"], var.classificacao_das_decisoes)
    error_message = "classificacao_das_decisoes tem de ser desligada, regra ou regra_e_par."
  }
}

variable "aviso_de_norma_de_fora" {
  description = "A norma citada e fora da base que não é decreto de Contagem também entra no aviso dos decretos, uma vez só por norma (contato/normas_atualizacao.py). Ligada em 23/12/2026 pela Decisão 214."
  type        = bool
  default     = true
}

variable "diario_do_tce_mg_bloqueado_sem_alarme" {
  description = "A recusa do diário do TCE-MG (403, 429 ou captcha) vai para a nota do relatório em vez do aviso, e a noite não sai com código 3 nem manda e-mail por causa dela. O diário recusou a nuvem dos Estados Unidos com HTTP 403 em 22/12/2026, e a Decisão 113 do Ramon (\"Sim, pode testar SP.\") tirou o alarme dessa leitura até ela funcionar. Desligada desde 23/12/2026, no pacote que passou o pedido por São Paulo (compras_diario_de_minas.tf): a recusa volta a avisar. As outras falhas continuam no aviso."
  type        = bool
  default     = false
}

variable "leitor_da_noite_tempo_s" {
  description = "O tempo máximo da noite inteira (arquivos e leitura de imagem), em segundos: 45 minutos dos arquivos, 55 da leitura de imagem e 5 de folga. Durante a carga das compras de 2024 e 2025 o programa soma sozinho 2 h e 15 min e volta a este valor quando ela acaba (contato/leitor_da_noite.py). Duas horas de 1 vCPU e 2 GB custam uns 8 centavos de dólar."
  type        = number
  default     = 6300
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

  # A linha de cada rodada mora no banco da captação (item 0.1.18): as operações runs.abrir e runs.fechar da função dele.
  dynamic "statement" {
    for_each = var.funcao_banco == "" ? [] : [var.funcao_banco]
    content {
      sid       = "RegistraARodadaNaCaptacao"
      actions   = ["lambda:InvokeFunction"]
      resources = ["arn:aws:lambda:${var.regiao}:${local.conta}:function:${statement.value}"]
    }
  }

  # Cada pedido ao diário do TCE-MG sai pela função de São Paulo (compras_diario_de_minas.tf), e só ela.
  statement {
    sid       = "ChamaORepasseDoDiarioDeMinas"
    actions   = ["lambda:InvokeFunction"]
    resources = [local.arn_diario_de_minas]
  }

  # O estado da atualização das fontes: só o prefixo atualizacao_das_fontes/ do balde. A listagem com o mesmo prefixo faz o S3
  # responder "não existe" (e não "acesso negado") na primeira noite, quando o pacote ainda não foi criado.
  statement {
    sid       = "EstadoDaAtualizacaoDasFontes"
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["arn:aws:s3:::${local.balde}/atualizacao_das_fontes/*"]
  }

  statement {
    sid       = "ListaOEstadoDaAtualizacaoDasFontes"
    actions   = ["s3:ListBucket"]
    resources = ["arn:aws:s3:::${local.balde}"]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["atualizacao_das_fontes/*"]
    }
  }

  # A chave dos dois modelos só entra quando a classificação das decisões usa o par.
  dynamic "statement" {
    for_each = var.classificacao_das_decisoes == "regra_e_par" ? [1] : []
    content {
      sid       = "LeAChaveDoModeloBarato"
      actions   = ["ssm:GetParameter"]
      resources = ["arn:aws:ssm:${var.regiao}:${local.conta}:parameter${var.leitura_do_modelo_parametro_da_chave}"]
    }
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
    command   = ["python", "-m", "contato.leitor_da_noite"]
    environment = [
      { name = "CONTATO_INSTANCIA", value = "compras" },
      { name = "AWS_REGION", value = var.regiao },
      { name = "LEITOR_DA_NOITE_LIGADO", value = var.leitor_da_noite_ligado ? "1" : "0" },
      { name = "LEITOR_DA_NOITE_TEMPO_S", value = tostring(var.leitor_da_noite_tempo_s) },
      { name = "LEITURA_DE_IMAGEM_LIGADA", value = var.leitura_de_imagem_ligada ? "1" : "0" },
      { name = "LEITURA_DE_IMAGEM_TEMPO_S", value = tostring(var.leitura_de_imagem_tempo_s) },
      { name = "LEITURA_DE_IMAGEM_TETO_PAGINAS", value = tostring(var.leitura_de_imagem_teto_de_paginas) },
      { name = "ATUALIZACAO_DAS_FONTES_LIGADA", value = var.atualizacao_das_fontes_ligada ? "1" : "0" },
      { name = "ATUALIZACAO_BALDE", value = local.balde },
      { name = "CLASSIFICACAO_DAS_DECISOES", value = var.classificacao_das_decisoes },
      { name = "AVISO_DE_NORMA_DE_FORA", value = var.aviso_de_norma_de_fora ? "1" : "0" },
      { name = "DIARIO_DO_TCE_MG_BLOQUEADO_SEM_ALARME", value = var.diario_do_tce_mg_bloqueado_sem_alarme ? "1" : "0" },
      { name = "DIARIO_DO_TCE_MG_POR_SAO_PAULO", value = var.diario_do_tce_mg_por_sao_paulo ? local.arn_diario_de_minas : "" }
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
  description                  = "Leitor único da noite, às 00:30: lê os arquivos das compras de Contagem e lê pelo OCR o que veio escaneado. Disparo simulado: aws ecs run-task com a definição desta tarefa."
  schedule_expression          = var.horario_leitura_de_imagem
  schedule_expression_timezone = "America/Sao_Paulo"
  state                        = var.leitor_da_noite_ligado ? "ENABLED" : "DISABLED"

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
