# Os alarmes de carga do banco compras-piloto (24/12/2026), o banco do piloto de compras de Contagem (banco_compras_piloto.tf), que os
# servidores usam a partir de 04/01/2027. Os de banco_alarmes.tf olham só o banco da captação (contato-venda).
# Entrada: as métricas que o RDS já publica no CloudWatch sem custo. O que acontece: cada alarme compara uma métrica com o limite abaixo.
# Saída: e-mail pelo tópico do alerta (alerta.tf) quando liga e quando volta ao normal. Desde 24/12/2026 (Decisão 239) o Escritório também
# lê os alarmes direto na nuvem, na primeira resposta do dia e depois de cada publicação.
#
# Os limites vêm do que este banco mediu de 18/12/2026, às 11:10 (quando nasceu), a 24/12/2026, às 21:15, em 1.850 períodos de 5 minutos:
#
# | Métrica                 | Metade do tempo | O pior da semana                             | Limite                     |
# | CPU média               | até 4,4%        | 87%, com 2 períodos seguidos acima de 30%    | 30% em 3 de 4 períodos     |
# | Conexões (máximo)       | até 1           | 10 com recusa em 21/12, e 12 em 23/12        | 9 em 2 de 3 períodos       |
# | Crédito de CPU (saldo)  | 288, o teto     | 280, depois de encher em 20/12               | abaixo de 200              |
# | Memória livre (máximo)  | 116 MB          | 75 MB, e 79 desde 24/12 (5 conexões fixas)   | abaixo de 65 MB, 5 min     |
# | Crédito de disco        | 99%             | 94%                                          | abaixo de 70%              |
#
# Passando a semana inteira por estes limites, a CPU, a memória e o crédito de disco não ligariam nenhuma vez. O crédito ligaria só no nascimento do banco, quando o
# saldo começa em zero. As conexões ligariam 5 vezes, em 21, 22 e 23/12. O ensaio com as medidas de cada minuto, as desta semana e as das duas quedas
# do contato-venda (12 e 23/12/2026), está em tests/test_alarmes_do_banco_de_compras.py.
#
# Custo: 5 alarmes padrão a US$ 0,10 por mês cada, US$ 0,50 por mês, porque a faixa gratuita de 10 alarmes já está usada.
# O nome começa por var.prefixo porque a política do tópico e a permissão do papel da publicação só aceitam alarme com esse começo.

# A CPU média de 30% em 3 de 4 períodos de 5 minutos. O db.t4g.micro ganha crédito para 10%, e 30% é o triplo disso. As publicações e as cargas da
# semana passaram disso por no máximo 2 períodos (31% e 87% em 19/12, 55% e 37% em 22/12), e a mais longa ficou em 18, 28, 28 e 21% (23/12).
resource "aws_cloudwatch_metric_alarm" "banco_compras_cpu_alta" {
  alarm_name          = "${var.prefixo}-banco-compras-cpu-alta"
  alarm_description   = "A CPU do banco compras-piloto ficou em 30% ou mais (media de 5 minutos) em 3 dos ultimos 4 periodos. Dia normal: 4 a 5%."
  namespace           = "AWS/RDS"
  metric_name         = "CPUUtilization"
  statistic           = "Average"
  period              = 300
  evaluation_periods  = 4
  datapoints_to_alarm = 3
  threshold           = 30
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerta.arn]
  ok_actions          = [aws_sns_topic.alerta.arn]

  dimensions = {
    DBInstanceIdentifier = aws_db_instance.compras_piloto.identifier
  }
}

# As conexões em 9 ou mais (o máximo do período) em 2 de 3 períodos. O usuário das funções (compras_app) tem teto de 10, e o alarme liga com 1 de
# folga. O pacote 404 deixa 5 abertas o tempo todo e prevê 6 ou 7 com 3 pessoas no Novo pedido, o que não liga. A métrica conta também o dono, na
# migração, e por isso já chegou a 12. A recusa de conexão tem alarme próprio (alerta.tf, compras_banco_conexao_recusada), que avisa na hora. Este mostra o banco perto do teto.
resource "aws_cloudwatch_metric_alarm" "banco_compras_conexoes_altas" {
  alarm_name          = "${var.prefixo}-banco-compras-conexoes-altas"
  alarm_description   = "O banco compras-piloto teve 9 conexoes abertas ou mais em 2 dos ultimos 3 periodos de 5 minutos. O teto do usuario das funcoes e 10."
  namespace           = "AWS/RDS"
  metric_name         = "DatabaseConnections"
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 3
  datapoints_to_alarm = 2
  threshold           = 9
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerta.arn]
  ok_actions          = [aws_sns_topic.alerta.arn]

  dimensions = {
    DBInstanceIdentifier = aws_db_instance.compras_piloto.identifier
  }
}

# O saldo de crédito de CPU abaixo de 200 (o máximo é 288). Desde que encheu, em 20/12/2026, ele nunca passou de 8 para baixo do máximo, e a queda
# de 88 só vem de horas de uso pesado. Com a CPU toda ocupada, 200 duram perto de 1 hora e 50 minutos. O RDS roda esta classe em modo ilimitado:
# sem saldo, o banco continua rápido e a AWS cobra o excedente. Se o banco for recriado, o saldo recomeça em zero e o alarme fica ligado mais de 1 dia.
resource "aws_cloudwatch_metric_alarm" "banco_compras_credito_de_cpu_baixo" {
  alarm_name          = "${var.prefixo}-banco-compras-credito-de-cpu-baixo"
  alarm_description   = "O saldo de credito de CPU do banco compras-piloto caiu abaixo de 200 (maximo 288, e 280 no pior dia normal). Sem saldo a AWS cobra o uso extra de CPU."
  namespace           = "AWS/RDS"
  metric_name         = "CPUCreditBalance"
  statistic           = "Minimum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 200
  comparison_operator = "LessThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerta.arn]
  ok_actions          = [aws_sns_topic.alerta.arn]

  dimensions = {
    DBInstanceIdentifier = aws_db_instance.compras_piloto.identifier
  }
}

# A memória livre abaixo de 65 MB por um período inteiro de 5 minutos (65 x 1024 x 1024 = 68.157.440 bytes, pelo máximo do período). O menor máximo
# da semana foi 75 MB, e a semana inteira não liga. Na queda do contato-venda de 12/12/2026, às 14:56, da mesma classe, ele ligaria às 13:57. Com 2
# períodos seguidos ele não ligaria naquele dia. O limite foi refeito em 27/12/2026, como ficou combinado, com as 5
# conexões fixas no ar desde 24/12: em 728 períodos de 5 minutos o menor máximo foi 79 MB (25/12, às 20:55), 1 em cada 100 ficou abaixo de 85, e a metade ficou em
# 106. Com 160 pessoas ao mesmo tempo, na medida de 27/12, a memória livre não desceu de 85. Os 65 MB continuam sem ligar à toa, e por isso não mudaram.
resource "aws_cloudwatch_metric_alarm" "banco_compras_memoria_baixa" {
  alarm_name          = "${var.prefixo}-banco-compras-memoria-baixa"
  alarm_description   = "A memoria livre do banco compras-piloto ficou abaixo de 65 MB por 5 minutos. O pior de 18 a 27/12/2026 foi 75 MB."
  namespace           = "AWS/RDS"
  metric_name         = "FreeableMemory"
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 68157440
  comparison_operator = "LessThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerta.arn]
  ok_actions          = [aws_sns_topic.alerta.arn]

  dimensions = {
    DBInstanceIdentifier = aws_db_instance.compras_piloto.identifier
  }
}

# O crédito de leitura do disco abaixo de 70%, a mesma regra do contato-venda (banco_alarmes.tf), da mesma classe, onde ele zerou antes das duas quedas.
# Neste banco o menor da semana foi 94%, e a semana inteira não liga. Quando toca: pare a consulta pesada que alguém roda à mão. Este banco não manda o
# registro das consultas à nuvem: o que há para ver é o registro da função, /aws/lambda/carga-mapa-compras-banco.
resource "aws_cloudwatch_metric_alarm" "banco_compras_credito_de_disco_baixo" {
  alarm_name          = "${var.prefixo}-banco-compras-credito-de-disco-baixo"
  alarm_description   = "O credito de leitura do disco do banco compras-piloto caiu abaixo de 70% (dia normal: 86% ou mais). Pare a consulta pesada a mao. O registro /aws/lambda/carga-mapa-compras-banco mostra as operacoes que falharam ou estouraram o tempo."
  namespace           = "AWS/RDS"
  metric_name         = "EBSByteBalance%"
  statistic           = "Minimum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 70
  comparison_operator = "LessThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerta.arn]
  ok_actions          = [aws_sns_topic.alerta.arn]

  dimensions = {
    DBInstanceIdentifier = aws_db_instance.compras_piloto.identifier
  }
}
