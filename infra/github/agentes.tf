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

# A chamada ao modelo de linguagem pelo Bedrock (o serviço da AWS que cobra o modelo por uso), para o perfil agentes
# medir e rodar a conferência dos contratos que os termos de busca acham. Entrada: a lista de modelos da variável
# abaixo. Saída: uma política gerenciada (um documento de permissão com nome próprio na conta), anexada ao usuário,
# que lê a lista de modelos e chama só os modelos nomeados, e só pelo perfil de inferência dos Estados Unidos (o
# endereço "us." que reparte o pedido entre regiões americanas).
#
# Por que não é política em linha: a soma das políticas em linha de um usuário tem teto de 2.048 caracteres na AWS.
# A agentes-leitura-da-carga, acima, ocupa 1.595, e esta ocuparia 1.173. A política gerenciada tem teto próprio, de
# 6.144 caracteres. Permissão nova do usuário entra aqui ou em outra política gerenciada, e não na política em linha.
#
# Por que existe (11/12/2026): o perfil agentes teve negadas a lista dos modelos, a lista dos perfis de inferência e
# a chamada mínima ao Claude Haiku 4.5, as três com "no identity-based policy allows". Sem a lista, os identificadores
# abaixo vieram da resposta da própria AWS à chamada negada (o Haiku 4.5) e da documentação pública (o Sonnet 4.5), e
# o primeiro uso depois de aplicada é conferir os dois na lista.
#
# A política não cria, muda nem apaga recurso da captação. O que ela gasta é o uso do modelo, cobrado por pedaço de
# texto.
#
# A assinatura do modelo (12/12/2026): o primeiro uso de um modelo de terceiro no Bedrock aceita, em nome da conta, a
# oferta dele no AWS Marketplace (a loja da AWS), e a AWS exige de quem faz essa primeira chamada as ações da loja. Em
# 11/12/2026 às 21:38 a chamada mínima ao Claude Haiku 4.5 voltou negada por falta de aws-marketplace:ViewSubscriptions
# e aws-marketplace:Subscribe. A declaração AssinaturaDoModeloSoPeloBedrock dá as três ações da loja só quando o
# pedido chega à loja pelo Bedrock (aws:CalledViaLast), como na política gerenciada AmazonBedrockLimitedAccess, da
# AWS. O perfil não assina nada direto na loja, e a assinatura só nasce de uma chamada a um dos modelos da variável
# abaixo, porque a chamada continua presa a eles. A descrição da política fica como está: mudá-la faria o Terraform
# apagar e recriar a política.
#
# A cota do Bedrock (12/12/2026): com a assinatura resolvida, a chamada mínima ao Claude Haiku 4.5 voltou três vezes,
# das 08:42 às 08:49, com "ThrottlingException: Too many tokens per day", e a leitura da cota pelo perfil agentes foi
# negada pelo teto. As declarações CotaDoBedrockLerEPedir e CotaDeQualquerServicoSoLer dão ao perfil ler o valor
# aplicado de cada cota do Service Quotas (o serviço da AWS que guarda o limite de cada conta) e pedir aumento, com o
# pedido preso ao Bedrock pela chave servicequotas:service. Só GetServiceQuota,
# ListRequestedServiceQuotaChangeHistoryByQuota e RequestServiceQuotaIncrease aceitam essa chave (referência de ações
# do Service Quotas, lida em 12/12/2026), e por isso as outras seis leituras vão sem condição.

variable "modelos_do_agente" {
  description = "Os modelos de linguagem que o perfil agentes chama, pelo identificador do Bedrock sem o prefixo do perfil de inferência."
  type        = list(string)
  default = [
    "anthropic.claude-haiku-4-5-20251001-v1:0",
    "anthropic.claude-sonnet-4-5-20250929-v1:0",
  ]
}

locals {
  perfis_de_inferencia = [for m in var.modelos_do_agente : "arn:aws:bedrock:${local.rc}:inference-profile/us.${m}"]
  modelos_base         = [for m in var.modelos_do_agente : "arn:aws:bedrock:*::foundation-model/${m}"]
}

resource "aws_iam_policy" "agentes_modelo_de_linguagem" {
  name        = "agentes-modelo-de-linguagem"
  description = "O perfil agentes le a lista de modelos do Bedrock e chama so os modelos nomeados."

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        # A lista dos modelos e dos perfis de inferência, e se a conta já tem cada modelo liberado. Só leitura.
        # Estas ações do Bedrock não aceitam recurso mais estreito que "*".
        Sid       = "ListaDosModelos", Effect = "Allow",
        Action    = ["bedrock:ListFoundationModels", "bedrock:GetFoundationModel", "bedrock:ListInferenceProfiles", "bedrock:GetInferenceProfile", "bedrock:GetFoundationModelAvailability"],
        Resource  = "*",
        Condition = local.so_nesta_regiao
      },
      {
        # A chamada entra pelo perfil de inferência de cada modelo nomeado, na região da conta.
        Sid      = "ChamadaPeloPerfilDeInferencia", Effect = "Allow",
        Action   = ["bedrock:InvokeModel"],
        Resource = local.perfis_de_inferencia
      },
      {
        # O perfil de inferência entrega o pedido ao modelo numa das regiões americanas. A AWS confere a permissão
        # também nesse modelo, e a condição só deixa passar o pedido que veio por um dos perfis acima.
        Sid       = "ChamadaNoModeloSoPeloPerfil", Effect = "Allow",
        Action    = ["bedrock:InvokeModel"],
        Resource  = local.modelos_base,
        Condition = { StringLike = { "bedrock:InferenceProfileArn" = local.perfis_de_inferencia } }
      },
      {
        # As ações da loja da AWS que a primeira chamada a um modelo de terceiro exige, só quando o pedido chega à
        # loja pelo Bedrock. Sem a condição, o perfil assinaria qualquer produto da loja.
        Sid       = "AssinaturaDoModeloSoPeloBedrock", Effect = "Allow",
        Action    = ["aws-marketplace:Subscribe", "aws-marketplace:ViewSubscriptions", "aws-marketplace:Unsubscribe"],
        Resource  = "*",
        Condition = { StringEquals = { "aws:CalledViaLast" = "bedrock.amazonaws.com" } }
      },
      {
        # A cota do Bedrock: ler o valor aplicado, o histórico de pedidos dela e pedir aumento. Só estas três ações do
        # Service Quotas aceitam a chave servicequotas:service, e a condição as prende ao Bedrock.
        Sid       = "CotaDoBedrockLerEPedir", Effect = "Allow",
        Action    = ["servicequotas:GetServiceQuota", "servicequotas:ListRequestedServiceQuotaChangeHistoryByQuota", "servicequotas:RequestServiceQuotaIncrease"],
        Resource  = "*",
        Condition = { StringEquals = { "servicequotas:service" = "bedrock" } }
      },
      {
        # As leituras de cota que não aceitam a chave servicequotas:service (a lista de serviços, a lista de cotas de
        # um serviço, os valores padrão, um pedido pelo identificador e o histórico geral de pedidos). Só leitura.
        Sid      = "CotaDeQualquerServicoSoLer", Effect = "Allow",
        Action   = ["servicequotas:ListServices", "servicequotas:ListServiceQuotas", "servicequotas:ListAWSDefaultServiceQuotas", "servicequotas:GetAWSDefaultServiceQuota", "servicequotas:GetRequestedServiceQuotaChange", "servicequotas:ListRequestedServiceQuotaChangeHistory"],
        Resource = "*"
      },
    ]
  })
}

resource "aws_iam_user_policy_attachment" "agentes_modelo_de_linguagem" {
  user       = var.usuario_agentes
  policy_arn = aws_iam_policy.agentes_modelo_de_linguagem.arn
}

# O envio do arquivo de uma fonte fechada, a que só abre pelo navegador (16/12/2026). Entrada: a lista das fontes
# fechadas, a mesma de contato/fonte_fechada.py (o tests/test_fonte_fechada.py reprova quando as duas divergem). Saída:
# uma política gerenciada que deixa o perfil agentes listar, gravar e reler só o que está em bruto/<fonte>/ do balde dos
# dados, o lugar que a carga da nuvem já lê. Quem usa é contato/envio_de_fonte_fechada.py, no Mac.
#
# Ela não dá nada que o usuário ainda não tivesse: a política antiga dele (agentes-captacao-politica, de fora deste
# Terraform) já grava em qualquer balde. O que muda é a permissão do envio ficar escrita no código, para ele continuar
# funcionando no dia em que a antiga for apertada. Apagar objeto fica de fora, porque o envio nunca apaga. O envio pede
# a lista da pasta antes de reler um objeto, porque sem a lista liberada no balde inteiro a AWS responde o objeto que
# não existe com acesso negado.

variable "fontes_fechadas" {
  description = "As fontes que só abrem pelo navegador, pelo nome da pasta delas no balde dos dados (bruto/<fonte>/). São as mesmas de FONTES, em contato/fonte_fechada.py."
  type        = list(string)
  default     = ["tce_mg"]
}

resource "aws_iam_policy" "agentes_envio_de_fonte_fechada" {
  name        = "agentes-envio-de-fonte-fechada"
  description = "O perfil agentes lista, grava e rele os arquivos das fontes fechadas no balde dos dados."

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        # O que já está na pasta da fonte, para o envio interrompido continuar do que falta.
        Sid       = "ListaAPastaDaFonte", Effect = "Allow",
        Action    = ["s3:ListBucket"],
        Resource  = local.dados,
        Condition = { StringLike = { "s3:prefix" = [for f in var.fontes_fechadas : "bruto/${f}/*"] } }
      },
      {
        # O arquivo que sobe, e o tamanho e o hash que o S3 guardou dele.
        Sid      = "GravaEReleAPastaDaFonte", Effect = "Allow",
        Action   = ["s3:PutObject", "s3:GetObject"],
        Resource = [for f in var.fontes_fechadas : "${local.dados}/bruto/${f}/*"]
      },
    ]
  })
}

resource "aws_iam_user_policy_attachment" "agentes_envio_de_fonte_fechada" {
  user       = var.usuario_agentes
  policy_arn = aws_iam_policy.agentes_envio_de_fonte_fechada.arn
}

# A prova de disparo dos alarmes (Decisão 94 do Ramon, 22/12/2026, perto das 15:45: "Decisão 94: sim", à pergunta "dou
# aos agentes a permissão de forçar um alarme para o estado de disparo, só em teste, para provar que o e-mail chega?").
# Entrada: o prefixo dos alarmes do projeto (carga-mapa). Saída: uma política gerenciada, anexada ao usuário dos
# agentes, com uma ação só, cloudwatch:SetAlarmState, e só nos alarmes cujo nome começa pelo prefixo.
#
# O que a ação faz: põe um alarme em ALARM ou OK na hora, sem mudar a métrica, a regra nem a função. O alarme em ALARM
# manda o e-mail pelo tópico carga-mapa-alerta como num erro de verdade, e na avaliação seguinte o CloudWatch o devolve
# ao estado que a métrica mostra. Por que existe: em 22/12/2026 três dos cinco alarmes novos (a tela e o banco do piloto
# e o leitor lento dos contratos) não tinham como disparar sem efeito no sistema, e nenhum agente tinha esta ação.
#
# Por que é política gerenciada: a soma das políticas em linha do usuário tem teto de 2.048 caracteres na AWS, e a
# agentes-leitura-da-carga já ocupa quase tudo (comentário da agentes-modelo-de-linguagem, acima).
resource "aws_iam_policy" "agentes_prova_de_alarme" {
  name        = "agentes-prova-de-alarme"
  description = "O perfil agentes forca o estado de um alarme do projeto, so para provar que o e-mail de alerta chega."

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        # Pôr em ALARM e voltar para OK, só nos alarmes do projeto.
        Sid      = "ForcaOEstadoDoAlarmeEmTeste", Effect = "Allow",
        Action   = ["cloudwatch:SetAlarmState"],
        Resource = "arn:aws:cloudwatch:${local.rc}:alarm:${var.prefixo}-*"
      },
    ]
  })
}

resource "aws_iam_user_policy_attachment" "agentes_prova_de_alarme" {
  user       = var.usuario_agentes
  policy_arn = aws_iam_policy.agentes_prova_de_alarme.arn
}
