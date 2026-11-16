# O alerta por e-mail das cargas. Entrada: os eventos que a própria AWS publica, sem custo, no barramento padrão da
# conta, quando um contêiner da varredura para, quando o job do Glue da Receita termina e quando uma execução dos
# fluxos do Airflow sem servidor muda de estado. O que acontece: três regras do EventBridge separam as falhas e as
# execuções que passaram do tempo, e cada uma escreve um texto curto com o que falhou. Saída: um e-mail para
# var.email_alerta, pelo tópico do SNS.
#
# Cada regra cobre um buraco que as outras deixam:
# 1- tarefa_parou_com_erro: todo contêiner do cluster que parou com código diferente de 0 ou nem chegou a subir. É a
#    única que vê a falha da carga mensal, porque o fluxo mensal sobe o contêiner e não espera o fim (o teto de uma
#    tarefa do Airflow sem servidor é 1 hora). Vale também para o fluxo diário e para a rodada à mão. O código 124 é o
#    teto de tempo do comando do fluxo mensal (timeout, em fluxos/carga_mensal.yaml.tftpl).
# 2- glue_da_receita_falhou: o job do Glue que termina em FAILED, TIMEOUT (o teto var.glue_teto_minutos) ou ERROR.
# 3- fluxo_falhou: a execução de um dos dois fluxos que falhou ou passou do tempo, e a tarefa do fluxo que passou do
#    tempo. Pega também a falha que nem chega a subir contêiner, como uma permissão que falta no RunTask.
#
# Custo: os eventos dos serviços da AWS no barramento padrão não cobram, o SNS dá 1 milhão de publicações e 1.000
# e-mails por mês sem custo, e a regra e o tópico parados não cobram nada. A inscrição do e-mail só vale depois do
# clique no link que a AWS manda para o endereço ("AWS Notification - Subscription Confirmation").

locals {
  nome_alerta = "${var.prefixo}-alerta"
  # O ARN dos dois fluxos começa assim e termina com um sufixo que o serviço sorteia (carga-mapa-mensal-ATyBNYmMW6).
  prefixo_fluxos = "arn:aws:airflow-serverless:${var.regiao}:${local.conta}:workflow/${var.prefixo}-"
}

resource "aws_sns_topic" "alerta" {
  name = local.nome_alerta
}

resource "aws_sns_topic_subscription" "alerta_email" {
  topic_arn = aws_sns_topic.alerta.arn
  protocol  = "email"
  endpoint  = var.email_alerta
}

# Só as três regras abaixo publicam no tópico.
data "aws_iam_policy_document" "alerta" {
  statement {
    sid       = "AsRegrasDaCargaPublicam"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.alerta.arn]

    principals {
      type        = "Service"
      identifiers = ["events.amazonaws.com"]
    }

    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values = [
        aws_cloudwatch_event_rule.tarefa_parou_com_erro.arn,
        aws_cloudwatch_event_rule.glue_da_receita_falhou.arn,
        aws_cloudwatch_event_rule.fluxo_falhou.arn,
      ]
    }
  }
}

resource "aws_sns_topic_policy" "alerta" {
  arn    = aws_sns_topic.alerta.arn
  policy = data.aws_iam_policy_document.alerta.json
}

# ---------- 1. o contêiner da varredura que parou com erro ----------

resource "aws_cloudwatch_event_rule" "tarefa_parou_com_erro" {
  name        = "${local.nome_alerta}-tarefa"
  description = "Contêiner do cluster ${var.prefixo} que parou com código diferente de 0 ou não subiu"
  event_pattern = jsonencode({
    source      = ["aws.ecs"]
    detail-type = ["ECS Task State Change"]
    detail = {
      clusterArn = [aws_ecs_cluster.carga.arn]
      lastStatus = ["STOPPED"]
      "$or" = [
        { containers = { exitCode = [{ anything-but = 0 }] } },
        { stopCode = ["TaskFailedToStart"] },
      ]
    }
  })
}

resource "aws_cloudwatch_event_target" "tarefa_parou_com_erro" {
  rule = aws_cloudwatch_event_rule.tarefa_parou_com_erro.name
  arn  = aws_sns_topic.alerta.arn

  input_transformer {
    input_paths = {
      comando = "$.detail.overrides.containerOverrides[0].command"
      codigo  = "$.detail.containers[0].exitCode"
      motivo  = "$.detail.stoppedReason"
      parada  = "$.detail.stopCode"
      quem    = "$.detail.startedBy"
      inicio  = "$.detail.startedAt"
      fim     = "$.detail.stoppedAt"
      tarefa  = "$.detail.taskArn"
      versao  = "$.detail.taskDefinitionArn"
    }
    input_template = <<-EOT
      "Carga do mapa: um contêiner da varredura parou com erro."
      "Comando: <comando>"
      "Código de saída: <codigo> (124 é o teto de tempo do fluxo mensal, e vazio é contêiner que não subiu)"
      "Motivo: <motivo> (<parada>)"
      "Início e fim (UTC): <inicio> a <fim>"
      "Quem subiu: <quem>"
      "Tarefa: <tarefa>"
      "Definição: <versao>"
      "O log fica no grupo /ecs/${local.nome_fontes}, no fluxo fontes/fontes/ seguido do id que fecha o ARN da tarefa, e a linha de JSON varredura diz cada comando que falhou."
    EOT
  }
}

# ---------- 2. o job do Glue da Receita ----------

resource "aws_cloudwatch_event_rule" "glue_da_receita_falhou" {
  name        = "${local.nome_alerta}-glue"
  description = "Job ${aws_glue_job.receita.name} que terminou em FAILED, TIMEOUT ou ERROR"
  event_pattern = jsonencode({
    source      = ["aws.glue"]
    detail-type = ["Glue Job State Change"]
    detail = {
      jobName = [aws_glue_job.receita.name]
      state   = ["FAILED", "TIMEOUT", "ERROR"]
    }
  })
}

resource "aws_cloudwatch_event_target" "glue_da_receita_falhou" {
  rule = aws_cloudwatch_event_rule.glue_da_receita_falhou.name
  arn  = aws_sns_topic.alerta.arn

  input_transformer {
    input_paths = {
      estado   = "$.detail.state"
      execucao = "$.detail.jobRunId"
      mensagem = "$.detail.message"
      hora     = "$.time"
    }
    input_template = <<-EOT
      "Carga do mapa: o job do Glue da Receita (${aws_glue_job.receita.name}) terminou em <estado>."
      "TIMEOUT quer dizer que ele passou de ${var.glue_teto_minutos} minutos."
      "Hora (UTC): <hora>"
      "Execução: <execucao>"
      "Mensagem: <mensagem>"
    EOT
  }
}

# ---------- 3. os dois fluxos do Airflow sem servidor ----------

resource "aws_cloudwatch_event_rule" "fluxo_falhou" {
  name        = "${local.nome_alerta}-fluxo"
  description = "Execução dos fluxos ${var.prefixo} que falhou ou passou do tempo"
  event_pattern = jsonencode({
    source = ["aws.airflow-serverless"]
    detail-type = [
      "MWAA Serverless Workflow Run Failed",
      "MWAA Serverless Workflow Run Timeout",
      "MWAA Serverless Task Timeout",
    ]
    resources = [{ prefix = local.prefixo_fluxos }]
  })
}

resource "aws_cloudwatch_event_target" "fluxo_falhou" {
  rule = aws_cloudwatch_event_rule.fluxo_falhou.name
  arn  = aws_sns_topic.alerta.arn

  input_transformer {
    input_paths = {
      tipo     = "$.detail-type"
      fluxo    = "$.resources[0]"
      execucao = "$.detail.workflowRunId"
      tarefa   = "$.detail.taskId"
      estado   = "$.detail.status"
      hora     = "$.time"
    }
    input_template = <<-EOT
      "Carga do mapa: <tipo>."
      "Fluxo: <fluxo>"
      "Execução: <execucao>, estado <estado>"
      "Tarefa (vazio quando o evento é da execução inteira): <tarefa>"
      "Hora (UTC): <hora>"
      "O log fica no grupo ${aws_cloudwatch_log_group.fluxos.name}."
    EOT
  }
}
