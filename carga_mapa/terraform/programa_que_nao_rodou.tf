# O alarme do programa que não rodou (item 0.1.18, Decisão 212 de 23/12/2026: só o tipo de alarme que o sistema já usa, com o e-mail que já
# existe). O alarme de erro (alerta.tf) só vê a rodada que começou e falhou. O relógio desligado, a permissão que falta e a função que
# não sobe não geram erro nenhum, e ninguém ficava sabendo.
#
# Entrada, em dois caminhos:
# 1- a métrica Invocations, que a Lambda publica de graça, nas funções que só o relógio delas chama.
# 2- a linha {"rodada_aberta": "<programa>"} que toda rodada escreve no registro (carga_mapa/rodada.py), contada por um filtro, nos
#    programas em que a contagem de chamadas não serve: a cópia noturna, que o toque de 5 em 5 minutos também chama, o leitor dos pagamentos,
#    que divide a função com a rotina do plano, e o leitor da noite, que é um contêiner.
# O que acontece: o alarme olha janelas de 1 hora e liga quando nenhuma das últimas `horas` teve rodada. Hora sem dado conta como hora
# sem rodada (treat_missing_data breaching). `horas` é o maior intervalo normal entre duas rodadas, mais 2 horas de folga.
# Saída: e-mail pelo tópico do alerta. O alarme só existe com o relógio do programa ligado.
#
# O que fica de fora: a rotina do plano anual, que roda por mês e por ano, porque o CloudWatch olha no máximo 7 dias para trás. E a
# comparação entre fontes, que é uma operação da função do banco da captação, chamada por todos os programas: o registro dela tem nome fora
# do prefixo desta pasta, e o papel da publicação não pode pôr filtro nele.
#
# Na publicação os três do filtro ligam uma vez, porque a métrica deles nasce vazia, e voltam ao normal depois da primeira rodada. Os três
# e-mails dessa noite são esperados. Tratar a hora sem dado como normal calaria o alarme também quando o programa não roda, e semear a
# métrica antes pediria ao papel da publicação uma permissão nova (cloudwatch:PutMetricData), só para essa noite.
# O alarme que olha mais de 24 horas é avaliado pela AWS uma vez por hora, só com os dados até a hora cheia. Por isso ele volta ao normal até
# 2 horas depois da rodada: a dos pagamentos de 24/12/2026 começou às 05:00, e o alarme dela voltou às 06:45.
# Custo: 10 alarmes acima da faixa gratuita, a US$ 0,10 por mês cada, US$ 1,00 por mês. As 3 métricas próprias cabem na faixa gratuita
# de 10 (com a da conexão recusada são 4).

locals {
  rodadas_pelas_chamadas = {
    for programa, d in {
      laco               = { funcao = local.nome_laco, horas = 3, ligado = local.com_laco && var.laco_ligado }                                        # de 15 em 15 minutos
      reserva            = { funcao = local.nome_reserva, horas = 10, ligado = local.com_laco && var.laco_ligado }                                    # das 22:20 às 06:00
      outras_modalidades = { funcao = local.nome_outras_modalidades, horas = 3, ligado = local.com_laco && local.outras_modalidades_ligado }          # de hora em hora
      leitor_lento       = { funcao = local.nome_leitor_lento, horas = 3, ligado = local.com_laco && local.leitor_lento_ligado }                      # de hora em hora
      leitura_do_modelo  = { funcao = local.nome_leitura_do_modelo, horas = 3, ligado = local.com_leitura_do_modelo && var.leitura_do_modelo_ligada } # de hora em hora
      prorrogacao        = { funcao = local.nome_prorrogacao, horas = 26, ligado = local.com_laco && local.prorrogacao_ligada }                       # uma vez por dia
      compras_catalogo   = { funcao = local.nome_compras_catalogo, horas = 140, ligado = var.catalogo_federal_ligado }                                # do domingo às 14:00 ao sábado às 08:00
    } : programa => d if d.ligado
  }

  rodadas_pelo_registro = {
    for programa, d in {
      compras_copia = {
        rodada = "carga-mapa-compras-copia", nome = local.nome_compras_copia, grupo = aws_cloudwatch_log_group.compras_copia.name
        horas  = 26, ligado = var.rotinas_compras_ligadas
      }
      compras_pagamentos = {
        rodada = "carga-mapa-compras-leitor pagamentos.ler", nome = "${local.nome_compras_leitor}-pagamentos", grupo = aws_cloudwatch_log_group.compras_leitor.name
        horas  = 26, ligado = var.leitor_compras_ligado
      }
      leitor_da_noite = {
        rodada = "carga-mapa-compras-leitura-imagem", nome = local.nome_leitura_de_imagem, grupo = aws_cloudwatch_log_group.leitura_de_imagem.name
        horas  = 26, ligado = local.com_fontes && var.leitor_da_noite_ligado
      }
    } : programa => d if d.ligado
  }
}

resource "aws_cloudwatch_metric_alarm" "funcao_que_nao_rodou" {
  for_each            = local.rodadas_pelas_chamadas
  alarm_name          = "${each.value.funcao}-nao-rodou"
  alarm_description   = "A funcao ${each.value.funcao} nao teve nenhuma rodada nas ultimas ${each.value.horas} horas"
  namespace           = "AWS/Lambda"
  metric_name         = "Invocations"
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = each.value.horas
  datapoints_to_alarm = each.value.horas
  threshold           = 1
  comparison_operator = "LessThanThreshold"
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.alerta.arn]

  dimensions = {
    FunctionName = each.value.funcao
  }
}

resource "aws_cloudwatch_log_metric_filter" "rodada_aberta" {
  for_each       = local.rodadas_pelo_registro
  name           = "${each.value.nome}-rodada-aberta"
  log_group_name = each.value.grupo
  pattern        = "{ $.rodada_aberta = \"${each.value.rodada}\" }"

  metric_transformation {
    name      = "${each.key}-rodada-aberta"
    namespace = local.alerta_namespace
    value     = "1"
  }
}

resource "aws_cloudwatch_metric_alarm" "programa_que_nao_rodou" {
  for_each            = local.rodadas_pelo_registro
  alarm_name          = "${each.value.nome}-nao-rodou"
  alarm_description   = "O programa ${each.value.rodada} nao teve nenhuma rodada nas ultimas ${each.value.horas} horas"
  namespace           = local.alerta_namespace
  metric_name         = "${each.key}-rodada-aberta"
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = each.value.horas
  datapoints_to_alarm = each.value.horas
  threshold           = 1
  comparison_operator = "LessThanThreshold"
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.alerta.arn]

  depends_on = [aws_cloudwatch_log_metric_filter.rodada_aberta]
}
