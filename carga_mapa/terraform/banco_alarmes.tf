# Os alarmes de carga do banco contato-venda (12/12/2026). Entrada: as métricas que o RDS já publica no CloudWatch sem
# custo (CPUUtilization, DatabaseConnections, CPUCreditBalance e, desde 13/12/2026, FreeableMemory). O que acontece: quatro alarmes comparam cada métrica com
# o limite abaixo. Saída: e-mail pelo tópico do alerta (alerta.tf) quando um liga, e outro quando volta ao normal.
#
# O motivo: em 12/12/2026, das 14:47 às 15:01, o banco ficou sobrecarregado e às 14:58 fechou conexões, e nenhum aviso
# saiu. Os limites vêm das métricas das 24 horas anteriores (perfil agentes, períodos de 5 minutos, horário de Brasília):
#
# | Métrica                | Dia normal              | Carga legítima da carga mensal | Incidente de 12/12             |
# | CPU média              | 4 a 5% (máxima até 9%)  | 20 a 26% por 10 a 15 minutos   | 20 a 33% por mais de 1 hora    |
# | Conexões (máximo)      | 0 a 2                   | até 10                         | 13 a 16                        |
# | Crédito de CPU (saldo) | 264 a 288               | 280 a 288                      | 261 às 14:50, e 0 às 15:00     |
#
# Corrigido em 24/12/2026, com a métrica relida: até a queda das 14:56 o saldo de crédito não passou de 261 para baixo. Ele foi a zero depois do
# reinício, então a falta de crédito não foi a causa, e o alarme de crédito não teria avisado. O evento do RDS das 14:59 daquele dia diz que a
# carga deixou a máquina quase sem memória. O alarme de crédito liga quando o banco reinicia em outra máquina ou depois de horas de uso pesado.
#
# Custo: 4 alarmes padrão do CloudWatch (de resolução de 5 minutos). A faixa gratuita cobre 10 alarmes, e esta pasta
# já tem 5 dos leitores mais 4 destes, 9 ao todo. Os alarmes mandam para o mesmo tópico (aws_sns_topic.alerta), cuja
# política já aceita o CloudWatch para alarmes com o nome começando por var.prefixo.

variable "banco_rds" {
  description = "O identificador da instância RDS PostgreSQL do contato (criada por scripts/aws/criar_banco_rds.sh, fora desta pasta). Os alarmes de banco_alarmes.tf olham essa instância."
  type        = string
  default     = "contato-venda"
}

# A CPU média de 25% em 3 de 4 períodos de 5 minutos. Os 20 a 26% da carga normal duram até 3 períodos e passam
# raspando ou ficam abaixo. O incidente de 13:33 às 14:43 teve 31,5, 28 e 25,5 em sequência e ligaria às 13:48.
resource "aws_cloudwatch_metric_alarm" "banco_cpu_alta" {
  alarm_name          = "${var.prefixo}-banco-cpu-alta"
  alarm_description   = "A CPU do banco contato-venda ficou em 25% ou mais (media de 5 minutos) em 3 dos ultimos 4 periodos. Dia normal: 4 a 5%."
  namespace           = "AWS/RDS"
  metric_name         = "CPUUtilization"
  statistic           = "Average"
  period              = 300
  evaluation_periods  = 4
  datapoints_to_alarm = 3
  threshold           = 25
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerta.arn]
  ok_actions          = [aws_sns_topic.alerta.arn]

  dimensions = {
    DBInstanceIdentifier = var.banco_rds
  }
}

# As conexões abertas em 9 ou mais (o máximo do período) em 2 de 3 períodos. De 12 a 24/12/2026 o limite foi 12, medido antes de o usuário das
# funções e das cargas (contato_lambda) ganhar o teto de 10, em 13/12. Depois do teto só o dono, sem teto, passa disso, e o banco nunca foi além
# de 11: o alarme não tinha como ligar, e ficou calado na queda de 23/12 às 09:42. Com 9 ele ligaria naquele dia às 08:01 e às 09:19, e mais nenhuma
# vez de 12/12 às 15:00 a 24/12 às 21:15. Fora do dia 23 as cargas chegaram a 8, em 17 e 22/12 à tarde, e a madrugada e a carga das 06:00 a 7.
resource "aws_cloudwatch_metric_alarm" "banco_conexoes_altas" {
  alarm_name          = "${var.prefixo}-banco-conexoes-altas"
  alarm_description   = "O banco contato-venda teve 9 conexoes abertas ou mais em 2 dos ultimos 3 periodos de 5 minutos. Dia normal: ate 2, cargas: ate 8. O teto do usuario das funcoes e 10."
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
    DBInstanceIdentifier = var.banco_rds
  }
}

# O saldo de crédito de CPU abaixo de 100 (o máximo do db.t4g.micro é 288). O saldo é estável em 264 a 288, e só ficou abaixo disso depois de o banco
# reiniciar com o saldo em zero, em 12 e em 22/12/2026.
resource "aws_cloudwatch_metric_alarm" "banco_credito_de_cpu_baixo" {
  alarm_name          = "${var.prefixo}-banco-credito-de-cpu-baixo"
  alarm_description   = "O saldo de credito de CPU do banco contato-venda caiu abaixo de 100 (maximo 288). Sem credito a CPU fica limitada a 10% e as chamadas passam do teto."
  namespace           = "AWS/RDS"
  metric_name         = "CPUCreditBalance"
  statistic           = "Minimum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 100
  comparison_operator = "LessThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerta.arn]
  ok_actions          = [aws_sns_topic.alerta.arn]

  dimensions = {
    DBInstanceIdentifier = var.banco_rds
  }
}

# A memória livre abaixo de 65 MB por um período inteiro de 5 minutos (65 x 1024 x 1024 = 68.157.440 bytes, porque a métrica vem em bytes, e pelo
# máximo do período). O banco tem 1 GB. De 13 a 24/12/2026 o limite foi 50 MB por 10 minutos, e a medida de cada minuto mostrou que ele não teria
# ligado na queda de 12/12 às 14:56, que o motivou: naquele dia a memória livre nunca ficou abaixo de 53 MB. Com 65 MB e 1 período ele ligaria às
# 13:57, 59 minutos antes, e nenhuma vez de 12/12 às 15:00 a 24/12/2026 às 21:15. Na queda de 23/12 às 09:42 a memória livre não baixou de 92 MB,
# então este alarme não a pega. O ensaio está em tests/test_alarmes_do_banco_de_compras.py.
resource "aws_cloudwatch_metric_alarm" "banco_memoria_baixa" {
  alarm_name          = "${var.prefixo}-banco-memoria-baixa"
  alarm_description   = "A memoria livre do banco contato-venda ficou abaixo de 65 MB por 5 minutos. De 13 a 24/12/2026 ela ficou acima de 90 MB. Antes da queda de 12/12: 53 a 80 MB."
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
    DBInstanceIdentifier = var.banco_rds
  }
}
