# Os alarmes de carga do banco contato-venda (12/12/2026). Entrada: as métricas que o RDS já publica no CloudWatch sem
# custo (CPUUtilization, DatabaseConnections e CPUCreditBalance). O que acontece: três alarmes comparam cada métrica com
# o limite abaixo. Saída: e-mail pelo tópico do alerta (alerta.tf) quando um liga, e outro quando volta ao normal.
#
# O motivo: em 12/12/2026, das 14:47 às 15:01, o banco ficou sobrecarregado e às 14:58 fechou conexões, e nenhum aviso
# saiu. Os limites vêm das métricas das 24 horas anteriores (perfil agentes, períodos de 5 minutos, horário de Brasília):
#
# | Métrica                | Dia normal              | Carga legítima da carga mensal | Incidente de 12/12             |
# | CPU média              | 4 a 5% (máxima até 9%)  | 20 a 26% por 10 a 15 minutos   | 20 a 33% por mais de 1 hora    |
# | Conexões (máximo)      | 0 a 2                   | até 10                         | 13 a 16                        |
# | Crédito de CPU (saldo) | 264 a 288               | 280 a 288                      | 0 às 14:43, e 2 às 15:43       |
#
# A causa do incidente foi o saldo de crédito de CPU do db.t4g.micro (a instância só roda acima de 10% de CPU gastando
# crédito, e o saldo foi de 264 às 14:13 para 0 às 14:43, quando a CPU caiu para o piso de 10%). Por isso o terceiro
# alarme: ele liga com o saldo abaixo de 100, uns 30 minutos antes de a instância ficar sem fôlego, e a CPU sozinha
# não mostraria isso, porque a média de 5 minutos do incidente nunca passou de 33%.
#
# Custo: 3 alarmes padrão do CloudWatch (de resolução de 5 minutos). A faixa gratuita cobre 10 alarmes, e esta pasta
# já tem 5 dos leitores mais 3 destes. Os alarmes mandam para o mesmo tópico (aws_sns_topic.alerta), cuja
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

# As conexões abertas em 12 ou mais (o máximo do período) em 2 de 3 períodos. A carga normal chega a 10, e o
# incidente passou por 13, 14 e 16 entre 14:13 e 14:43.
resource "aws_cloudwatch_metric_alarm" "banco_conexoes_altas" {
  alarm_name          = "${var.prefixo}-banco-conexoes-altas"
  alarm_description   = "O banco contato-venda teve 12 conexoes abertas ou mais em 2 dos ultimos 3 periodos de 5 minutos. Dia normal: ate 2, carga pesada: ate 10."
  namespace           = "AWS/RDS"
  metric_name         = "DatabaseConnections"
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 3
  datapoints_to_alarm = 2
  threshold           = 12
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerta.arn]
  ok_actions          = [aws_sns_topic.alerta.arn]

  dimensions = {
    DBInstanceIdentifier = var.banco_rds
  }
}

# O saldo de crédito de CPU abaixo de 100 (o máximo do db.t4g.micro é 288). O saldo é estável em 264 a 288 e só caiu
# abaixo disso na carga de 12/12, de 268 às 13:43 para 0 às 14:43.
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
