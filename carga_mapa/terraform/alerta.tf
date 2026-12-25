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
# 4- leitura_incompleta (08/12/2026): a quarta regra, e a única que não vem de serviço da AWS. O laço do PNCP publica
#    o evento leitura.incompleta no barramento da captação quando um dia fechado continua com menos que o total das
#    compras no banco dois dias depois de entrar na releitura (carga_mapa/laco.py, reler_incompletos), e a regra
#    fica nesse barramento. O evento de barramento próprio cobra 1 dólar por milhão, e este sai no máximo uma vez
#    por dia para cada dia incompleto.
#    A quinta regra, arquivo_atrasado (16/12/2026), fica no mesmo barramento. A conferência diária das fontes fechadas
#    (as que só abrem pelo navegador, e que o Mac visita, baixa e envia) publica o evento arquivo.atrasado quando o Mac
#    está há dias sem entrar no site de uma delas (contato/jobs/carga_fonte_fechada.py). Sai um evento por atraso.
#    Desde 17/12/2026 o mesmo evento também sai quando a carga de uma pasta nova falhou ou só entrou depois da primeira
#    noite, um por pasta e por caso, e o texto do e-mail vem do próprio evento (assunto e o_que_fazer).
#
# 5- os alarmes dos leitores (10/12/2026): os cinco programas agendados de leitura do Portal têm, cada um, um alarme do
#    CloudWatch sobre os erros da função, e todos mandam e-mail por este tópico quando ligam. A regra de cada alarme
#    fica ao lado da função dele (laco.tf, outras_modalidades.tf, prorrogacao.tf e historico.tf). Dez alarmes sem
#    custo cabem na faixa gratuita do CloudWatch.
#
# 6- os alarmes das quatro funções que não tinham nenhum (13/12/2026, no fim deste arquivo): a função do lote do
#    modelo, a da migração, a do banco da venda e a da porta. Cada um liga com 1 erro da função em 1 hora. Com eles
#    a pasta passa a ter 14 alarmes, 4 acima da faixa gratuita de 10, a US$ 0,10 por alarme por mês.
#
# 7- alarme em todo programa agendado (22/12/2026, Decisão 80 do chat do Escritório, registro 1179): a cópia noturna
#    falhou nas noites de 18 a 21/12 sem avisar ninguém, porque não tinha alarme. Entram no mesmo bloco do item 6 as
#    quatro funções do piloto de compras que um relógio chama e que não tinham alarme (o catálogo, o leitor de
#    pagamentos e dos planos, a tela e o banco do piloto), e o leitor lento dos contratos ganha o dele ao lado da função
#    (leitor_lento.tf). O leitor da noite das 00:30 é um contêiner do cluster da carga, e a regra 1 deste arquivo já
#    avisa quando ele para com erro. O teste tests/test_alarmes.py falha quando um relógio novo chama uma função sem
#    alarme. São 22 alarmes com o do modelo da busca por sentido (Decisão 118) e o da seção 7 (Decisão 122), 12 acima da faixa gratuita, cerca de US$ 1,20 por mês.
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

# Só as cinco regras deste arquivo e os alarmes publicam no tópico por aqui. A conferência diária dos programas agendados publica pela
# permissão do papel dela (confere_agendados.tf).
data "aws_iam_policy_document" "alerta" {
  # Os cinco alarmes dos programas agendados de leitura (10/12/2026): o laço de 15 minutos e a reserva (laco.tf), o
  # leitor de pregão, concorrência e inexigibilidade (outras_modalidades.tf), a conferência de prorrogação
  # (prorrogacao.tf) e o robô de histórico dos contratos (historico.tf). O CloudWatch só publica no tópico com esta
  # permissão, e ela vale só para alarme desta conta com o nome começando pelo prefixo.
  statement {
    sid       = "OsAlarmesDosLeitoresPublicam"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.alerta.arn]

    principals {
      type        = "Service"
      identifiers = ["cloudwatch.amazonaws.com"]
    }

    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = ["arn:aws:cloudwatch:${var.regiao}:${local.conta}:alarm:${var.prefixo}-*"]
    }
  }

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
        aws_cloudwatch_event_rule.leitura_incompleta.arn,
        aws_cloudwatch_event_rule.arquivo_atrasado.arn,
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
      conteiner = "$.detail.containers[0].name"
      comando   = "$.detail.overrides.containerOverrides[0].command"
      codigo    = "$.detail.containers[0].exitCode"
      motivo    = "$.detail.stoppedReason"
      parada    = "$.detail.stopCode"
      quem      = "$.detail.startedBy"
      inicio    = "$.detail.startedAt"
      fim       = "$.detail.stoppedAt"
      tarefa    = "$.detail.taskArn"
      versao    = "$.detail.taskDefinitionArn"
    }
    input_template = <<-EOT
      "Carga do mapa: o contêiner <conteiner> parou com erro."
      "Comando: <comando>"
      "Código de saída: <codigo> (124 é o teto de tempo do fluxo mensal, 3 no contêiner leitura-de-imagem é o aviso da atualização das fontes ou de compra ou arquivo escaneado que o portal recusou duas vezes, e vazio é contêiner que não subiu)"
      "Motivo: <motivo> (<parada>)"
      "Início e fim (UTC): <inicio> a <fim>"
      "Quem subiu: <quem>"
      "Tarefa: <tarefa>"
      "Definição: <versao>"
      "Registro do contêiner fontes: grupo ${aws_cloudwatch_log_group.fontes.name}, no fluxo fontes/fontes/ seguido do id que fecha o ARN da tarefa. A linha de JSON varredura diz cada comando que falhou."
      "Registro do contêiner leitura-de-imagem: grupo ${aws_cloudwatch_log_group.leitura_de_imagem.name}, no fluxo leitura/leitura-de-imagem/ seguido do mesmo id. A linha de JSON leitor_da_noite traz o motivo: em fontes, no campo aviso, o da atualização das fontes. Em arquivos e em imagem, no campo entraram_na_lista, a compra e o arquivo que o portal recusou de novo. A lista inteira sai pela operação recusas_do_portal.lista da ${local.nome_compras_banco}."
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

# ---------- 4. o dia do PNCP que continua incompleto no banco ----------

resource "aws_cloudwatch_event_rule" "leitura_incompleta" {
  name           = "${local.nome_alerta}-leitura"
  description    = "Dia da lista do PNCP que continua abaixo do mínimo no banco dois dias depois de entrar na releitura"
  event_bus_name = aws_cloudwatch_event_bus.captacao.name
  event_pattern = jsonencode({
    source      = ["bringdata.carga_mapa"]
    detail-type = ["leitura.incompleta"]
  })
}

resource "aws_cloudwatch_event_target" "leitura_incompleta" {
  rule           = aws_cloudwatch_event_rule.leitura_incompleta.name
  event_bus_name = aws_cloudwatch_event_bus.captacao.name
  arn            = aws_sns_topic.alerta.arn

  input_transformer {
    input_paths = {
      lista   = "$.detail.lista"
      quantos = "$.detail.quantos"
      dias    = "$.detail.dias"
      minimo  = "$.detail.minimo_pct"
      hora    = "$.time"
    }
    input_template = <<-EOT
      "Carga do mapa: <quantos> dia(s) da lista <lista> do PNCP continuam com menos de <minimo>% das compras no banco, dois dias depois de entrar na releitura."
      "Dias, com as compras gravadas e o total que o PNCP disse ter: <dias>"
      "Hora (UTC): <hora>"
      "O laço relê cada um desses dias uma vez a cada 24 horas. A linha de cada dia fica na tabela progresso_da_leitura_por_data_e_fonte do banco da venda, e o resumo de cada rodada fica no log da função ${local.nome_laco}, no campo releitura."
    EOT
  }
}

# ---------- o Mac há dias sem entrar no site de uma fonte fechada, ou a carga da pasta nova que falhou ou atrasou ----------

resource "aws_cloudwatch_event_rule" "arquivo_atrasado" {
  name           = "${local.nome_alerta}-arquivo"
  description    = "O Mac há dias sem entrar no site de uma fonte fechada, ou a carga da pasta nova que falhou ou atrasou"
  event_bus_name = aws_cloudwatch_event_bus.captacao.name
  event_pattern = jsonencode({
    source      = ["bringdata.carga_mapa"]
    detail-type = ["arquivo.atrasado"]
  })
}

resource "aws_cloudwatch_event_target" "arquivo_atrasado" {
  rule           = aws_cloudwatch_event_rule.arquivo_atrasado.name
  event_bus_name = aws_cloudwatch_event_bus.captacao.name
  arn            = aws_sns_topic.alerta.arn

  input_transformer {
    input_paths = {
      descricao   = "$.detail.descricao"
      assunto     = "$.detail.assunto"
      visita      = "$.detail.visita"
      ultimo      = "$.detail.ultimo"
      motivo      = "$.detail.motivo"
      o_que_fazer = "$.detail.o_que_fazer"
    }
    input_template = <<-EOT
      "Captação, fonte <descricao>: <assunto>"
      "Última visita completa ao site: <visita>"
      "Último arquivo completo na nuvem: <ultimo>"
      "Motivo: <motivo>"
      "O que fazer: <o_que_fazer>"
      "Este e-mail sai uma vez só para cada caso."
    EOT
  }
}

# ---------- 6. as funções que não tinham alarme ----------
# Entrada: a métrica Errors que a Lambda já publica de graça para cada função (a chamada que termina com exceção ou
# passa do tempo). O que acontece: um alarme por função liga com 1 erro em 5 minutos e volta ao normal uns 15 minutos
# depois, para o erro seguinte avisar de novo. Saída: e-mail pelo tópico do alerta. O nome começa por var.prefixo
# porque a política do tópico e a permissão do papel da publicação só aceitam alarme com esse começo.
#
# As funções (quatro até 21/12/2026, e a cópia noturna das compras é a quinta): a do lote do modelo (lote_modelo.tf) e a da migração (migracao.tf) nascem nesta pasta. A do banco
# da venda (var.funcao_banco, chamada todo dia às 06:50 pelo batimento e por todos os leitores) e a da porta
# (var.funcao_porta) nascem fora dela, e por isso entram pelo nome.

locals {
  funcoes_com_alarme_de_erro = {
    lote_modelo = { funcao = local.nome_lote_modelo, alarme = "${local.nome_lote_modelo}-com-erro" }
    migracao    = { funcao = local.nome_migracao, alarme = "${local.nome_migracao}-com-erro" }
    banco       = { funcao = var.funcao_banco, alarme = "${var.prefixo}-${var.funcao_banco}-com-erro" }
    porta       = { funcao = var.funcao_porta, alarme = "${var.prefixo}-${var.funcao_porta}-com-erro" }
    # a cópia noturna das compras (21/12/2026): a AWS não a repete desde 23/12/2026, e a primeira falha da rodada avisa por e-mail
    compras_copia = { funcao = local.nome_compras_copia, alarme = "${local.nome_compras_copia}-com-erro" }
    # as funções do piloto de compras que um relógio chama (22/12/2026, item 7 do cabeçalho): o catálogo federal
    # (sábado e domingo), o leitor de pagamentos e dos planos mensal e anual, e a tela e o banco do piloto, que o
    # toque de 5 em 5 minutos chama e que respondem às pessoas na tela
    compras_catalogo = { funcao = local.nome_compras_catalogo, alarme = "${local.nome_compras_catalogo}-com-erro" }
    compras_leitor   = { funcao = local.nome_compras_leitor, alarme = "${local.nome_compras_leitor}-com-erro" }
    compras_tela     = { funcao = local.nome_compras_tela, alarme = "${local.nome_compras_tela}-com-erro" }
    compras_banco    = { funcao = local.nome_compras_banco, alarme = "${local.nome_compras_banco}-com-erro" }
    # o modelo aberto da busca por sentido (Decisão 118), que o mesmo toque chama
    compras_sentido = { funcao = local.nome_compras_sentido, alarme = "${local.nome_compras_sentido}-com-erro" }
  }

  # Quantas janelas de 5 minutos o alarme de erro olha, na função que pode falhar depois de 15 minutos (24/12/2026). A métrica Errors leva a
  # hora em que a chamada COMEÇOU, e o alarme de 1 janela só enxerga os últimos 15 minutos. A leitura dos pagamentos que começou às 05:00:49
  # falhou às 05:15:06: às 05:16 o alarme já olhava das 05:01 em diante, e a falha não avisou ninguém. Com 4 janelas ele olha pelo menos 20
  # minutos, mais do que os 900 s que a função pode durar. Um erro só continua bastando para ligar, e ele prende o alarme uns 30 minutos.
  # O alarme da conferência de prorrogação (prorrogacao.tf) tem a mesma conta, e o tests/test_alarmes.py confere todos.
  # A cópia das compras do dia pode durar 600 s, e o toque de 5 em 5 minutos (compras_toque.tf) chama a mesma função e grava um ponto com zero
  # erro. Com 1 janela o alarme dela olhava só o ponto mais novo e perdia a falha que demora mais de uns 4 minutos.
  janelas_do_alarme_de_erro = {
    compras_catalogo = 4
    compras_copia    = 4
    compras_leitor   = 4
    migracao         = 4
  }
}

# A janela é de 5 minutos desde 22/12/2026 (Decisão 95 do chat do Escritório). Com a janela de 1 hora, um erro só
# deixava o alarme ligado umas 3 horas, porque a métrica Errors só existe na hora em que houve chamada e o CloudWatch
# continua olhando o último ponto que existe por 3 períodos. Medido em 22/12/2026: o alarme do catálogo voltou a
# ligar às 15:57 pelo ponto das 13:09 e só voltou ao normal sozinho às 16:11. Nesse tempo, uma falha nova não manda
# e-mail, porque alarme já ligado não avisa de novo. Com 5 minutos o mesmo erro prende o alarme uns 15 minutos. O preço
# é o mesmo (alarme de resolução padrão, US$ 0,10 por mês acima da faixa gratuita), e o erro continua sendo visto,
# porque a soma de 5 minutos conta toda chamada que terminou com erro.
resource "aws_cloudwatch_metric_alarm" "funcao_com_erro" {
  for_each            = local.funcoes_com_alarme_de_erro
  alarm_name          = each.value.alarme
  alarm_description   = "A funcao ${each.value.funcao} terminou uma chamada com erro"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = lookup(local.janelas_do_alarme_de_erro, each.key, 1)
  datapoints_to_alarm = contains(keys(local.janelas_do_alarme_de_erro), each.key) ? 1 : null
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerta.arn]

  dimensions = {
    FunctionName = each.value.funcao
  }
}

# ---------- 7. a conexão que não abre no banco do piloto (22/12/2026, Decisão 122 do chat do Escritório) ----------
# Entrada: o registro (log) da função do banco do piloto (carga-mapa-compras-banco). A função devolve toda falha como
# resposta, sem terminar com erro, então a métrica Errors do alarme funcao_com_erro não vê a conexão recusada: as 25
# recusas de 21/12/2026 às 19h ("too many connections for role") não acenderam nada. Cada falha escreve no registro a
# linha "[compras-banco] <op>: OperationalError: nao deu para abrir <destino sem senha>: <motivo>" (o texto vem de
# contato/db.py, função abrir). O que acontece: o filtro conta essas linhas numa métrica própria, e o alarme liga com
# 1 linha em 5 minutos. Nas outras horas o filtro publica 0, porque a função escreve no registro a cada toque de 5 em
# 5 minutos, e o alarme volta ao normal no período seguinte sem recusa. Saída: e-mail pelo tópico do alerta. O código
# da função não muda. A tela do piloto lê pelo banco, então a recusa que derruba a tela aparece neste mesmo registro.
# Custo: a métrica entra na faixa gratuita de 10 métricas próprias (a conta não tinha nenhuma em 22/12/2026), e o
# alarme custa US$ 0,10 por mês acima da faixa gratuita de alarmes.
locals {
  alerta_namespace           = "carga-mapa/alerta"
  alerta_conexao_recusada    = "compras-banco-conexao-recusada"
  padrao_da_conexao_recusada = "\"[compras-banco]\" \"OperationalError\" \"nao deu para abrir\""
}

resource "aws_cloudwatch_log_metric_filter" "compras_banco_conexao_recusada" {
  name           = "${local.nome_compras_banco}-conexao-recusada"
  log_group_name = aws_cloudwatch_log_group.compras_banco.name
  pattern        = local.padrao_da_conexao_recusada

  metric_transformation {
    name          = local.alerta_conexao_recusada
    namespace     = local.alerta_namespace
    value         = "1"
    default_value = "0"
  }
}

resource "aws_cloudwatch_metric_alarm" "compras_banco_conexao_recusada" {
  alarm_name          = "${local.nome_compras_banco}-conexao-recusada"
  alarm_description   = "A funcao ${local.nome_compras_banco} nao conseguiu abrir a conexao com o banco do piloto"
  namespace           = local.alerta_namespace
  metric_name         = local.alerta_conexao_recusada
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerta.arn]

  depends_on = [aws_cloudwatch_log_metric_filter.compras_banco_conexao_recusada]
}
