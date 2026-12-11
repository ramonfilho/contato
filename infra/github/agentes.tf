# A leitura que falta ao perfil agentes da linha de comando (o usuário agentes-captacao) para conferir a carga sem o
# login do administrador. Entrada: o nome do usuário, que nasceu fora deste Terraform em 06/11/2026. Saída: uma
# política em linha no usuário, só com ações de leitura. Nenhuma ação daqui cria, muda, apaga ou roda recurso.
#
# Por que existe (11/12/2026): na semana de 08/12 o perfil agentes teve negadas as leituras abaixo, e cada uma virou
# "não foi conferido" no relato de uma publicação ou pedido de login do administrador, que vence em 12 horas.
#
# A política antiga do usuário (agentes-captacao-politica) nega toda ação de IAM com "User" no nome. Por isso o
# próprio usuário não aplica nem lê esta política em linha, e quem aplica é o administrador, uma vez.

variable "usuario_agentes" {
  description = "O usuário de IAM do perfil agentes da linha de comando."
  type        = string
  default     = "agentes-captacao"
}

locals {
  so_nesta_regiao = { StringEquals = { "aws:RequestedRegion" = var.regiao } }
}

resource "aws_iam_user_policy" "agentes_leitura_da_carga" {
  name = "agentes-leitura-da-carga"
  user = var.usuario_agentes

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        # Quantas inscrições do tópico de alerta estão confirmadas e quantas estão pendentes, e a lista delas.
        Sid      = "InscricaoDoAlerta", Effect = "Allow",
        Action   = ["sns:GetTopicAttributes", "sns:ListSubscriptionsByTopic"],
        Resource = local.topicos
      },
      {
        # A revisão da definição de tarefa da carga e a imagem para onde ela aponta, e a tarefa que rodou ou parou.
        # Estas ações do ECS não aceitam recurso mais estreito que "*".
        Sid       = "TarefaDoConteiner", Effect = "Allow",
        Action    = ["ecs:DescribeTaskDefinition", "ecs:ListTaskDefinitions", "ecs:ListClusters", "ecs:ListTasks", "ecs:DescribeTasks"],
        Resource  = "*",
        Condition = local.so_nesta_regiao
      },
      {
        # As etiquetas e as datas das imagens dos repositórios carga-mapa-*. Não baixa imagem.
        Sid      = "ImagensDaCarga", Effect = "Allow",
        Action   = ["ecr:DescribeImages", "ecr:DescribeRepositories"],
        Resource = "arn:aws:ecr:${local.rc}:repository/${var.prefixo}-*"
      },
      {
        # As regras de evento que mandam o e-mail de alerta, e o alvo de cada uma.
        Sid       = "RegrasDeEvento", Effect = "Allow",
        Action    = ["events:ListRules", "events:DescribeRule", "events:ListTargetsByRule"],
        Resource  = "*",
        Condition = local.so_nesta_regiao
      },
      {
        # O job da Receita no Glue e o resultado de cada execução dele (a carga mensal).
        Sid      = "JobDaReceita", Effect = "Allow",
        Action   = ["glue:GetJob", "glue:GetJobRun", "glue:GetJobRuns"],
        Resource = local.jobs_glue
      },
      {
        # Os fluxos diário e mensal do Airflow sem servidor e o resultado de cada rodada deles.
        Sid       = "FluxosDaCarga", Effect = "Allow",
        Action    = ["airflow-serverless:Get*", "airflow-serverless:List*"],
        Resource  = "*",
        Condition = local.so_nesta_regiao
      },
      {
        # Os números por trás dos alarmes (erros e duração de cada função por hora). O estado dos alarmes o usuário
        # já lê desde 10/12/2026.
        Sid       = "MetricasDosAlarmes", Effect = "Allow",
        Action    = ["cloudwatch:GetMetricStatistics", "cloudwatch:GetMetricData", "cloudwatch:ListMetrics"],
        Resource  = "*",
        Condition = local.so_nesta_regiao
      },
      {
        # A política antiga do próprio usuário, para o agente dizer o que ela libera sem pedir ao administrador.
        Sid      = "APropriaPolitica", Effect = "Allow",
        Action   = ["iam:GetPolicy", "iam:GetPolicyVersion", "iam:ListPolicyVersions"],
        Resource = "arn:aws:iam::${local.conta}:policy/agentes-captacao-politica"
      },
    ]
  })
}
