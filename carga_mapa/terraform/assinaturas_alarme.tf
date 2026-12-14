# O alarme da leitura das assinaturas do Portal (14/12/2026, decisão 1014 do registro do Escritório). Entrada: a linha
# de resumo que a tarefa carga_pncp_assinatura escreve no grupo de log das fontes ao fim de cada rodada. Ela começa com
# "[carga_pncp_assinatura] venda" e traz o resumo em JSON, com as chaves em ordem alfabética
# (contato/jobs/carga_pncp_assinatura.py). O que acontece: dois filtros de métrica leem essa linha e gravam um ponto na
# mesma métrica. O filtro da sobra grava 1 quando janelas_para_a_proxima é maior que 0 ou portal_recusou é verdadeiro,
# e o filtro da rodada limpa grava 0 quando janelas_para_a_proxima é 0 e portal_recusou é falso. O alarme liga com o
# ponto 1, continua ligado enquanto não chega ponto novo (treat_missing_data = "ignore", porque a tarefa roda uma vez
# por dia) e volta ao normal sozinho com o ponto 0 da primeira rodada sem sobra. Saída: um e-mail pelo tópico do alerta
# quando o alarme liga. A tarefa continua terminando com sucesso, e a carga diária segue.
#
# Os dois padrões são expressões regulares do CloudWatch Logs, entre sinais de porcentagem. Ele não aceita parênteses,
# aspas nem espaço dentro da expressão, e por isso o ponto casa com a aspa que fecha a chave e o \s casa com o espaço
# depois dos dois-pontos. Como as chaves saem em ordem alfabética, janelas_para_a_proxima vem sempre antes de
# portal_recusou. O tests/test_alarme_das_assinaturas.py aplica os dois padrões à linha que o job escreve de verdade.
# Um grupo de log aceita até 5 filtros com expressão regular, e este arquivo usa 2 dos 5 do grupo das fontes.
#
# Custo: o filtro de métrica não cobra. A métrica é a primeira métrica própria que este repositório cria, e as 10
# primeiras da conta não cobram (fora da faixa gratuita ela custa US$ 0,30 por mês). O alarme é o 15º da pasta, 5 acima
# da faixa gratuita de 10, a US$ 0,10 por mês.

locals {
  nome_alarme_das_assinaturas   = "${var.prefixo}-assinaturas-com-janela-pendente"
  metrica_das_assinaturas       = "AssinaturasRodadaComSobra"
  espaco_da_metrica_assinaturas = "CargaMapa"
  padrao_assinaturas_com_sobra  = "%carga_pncp_assinatura.*janelas_para_a_proxima.:\\s[1-9]|carga_pncp_assinatura.*portal_recusou.:\\strue%"
  padrao_assinaturas_sem_sobra  = "%carga_pncp_assinatura.*janelas_para_a_proxima.:\\s0,.*portal_recusou.:\\sfalse%"
}

resource "aws_cloudwatch_log_metric_filter" "assinaturas_com_sobra" {
  name           = "${var.prefixo}-assinaturas-com-sobra"
  log_group_name = aws_cloudwatch_log_group.fontes.name
  pattern        = local.padrao_assinaturas_com_sobra

  metric_transformation {
    name      = local.metrica_das_assinaturas
    namespace = local.espaco_da_metrica_assinaturas
    value     = "1"
  }
}

resource "aws_cloudwatch_log_metric_filter" "assinaturas_sem_sobra" {
  name           = "${var.prefixo}-assinaturas-sem-sobra"
  log_group_name = aws_cloudwatch_log_group.fontes.name
  pattern        = local.padrao_assinaturas_sem_sobra

  metric_transformation {
    name      = local.metrica_das_assinaturas
    namespace = local.espaco_da_metrica_assinaturas
    value     = "0"
  }
}

resource "aws_cloudwatch_metric_alarm" "assinaturas_com_janela_pendente" {
  alarm_name          = local.nome_alarme_das_assinaturas
  alarm_description   = "A leitura das assinaturas do Portal deixou janela de consulta para a proxima rodada, ou o Portal recusou um pedido"
  namespace           = local.espaco_da_metrica_assinaturas
  metric_name         = local.metrica_das_assinaturas
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "ignore"
  alarm_actions       = [aws_sns_topic.alerta.arn]

  depends_on = [
    aws_cloudwatch_log_metric_filter.assinaturas_com_sobra,
    aws_cloudwatch_log_metric_filter.assinaturas_sem_sobra,
  ]
}
