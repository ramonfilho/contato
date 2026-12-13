# Os contratos do Tribunal de Contas de Minas na nuvem (12/12/2026): o relógio da comparação com o Portal. A agenda
# mensal da carga é o fluxo tcemg do Airflow sem servidor, em fontes.tf (local.fluxos) e no YAML
# carga_mapa/fluxos/carga_tce_mg.yaml.tftpl.
#
# Desde 13/12/2026 o relógio está desligado (comparacao_tce_mg_ligada = false em variables.tf): a comparação cumpriu o objetivo.
#
# Entrada: o relógio, no ritmo var.ritmo_comparacao_tce_mg (a cada 2 minutos). O que acontece: o EventBridge Scheduler
# chama a Lambda banco (var.funcao_banco) pelo papel do relógio (laco.tf, que ganha a permissão de chamar essa função),
# com a operação contratos_do_tribunal.comparar_com_o_portal, o limite var.limite_comparacao_tce_mg e nenhum cursor.
# Sem cursor, a operação pega as linhas ainda sem resultado pelo índice da coluna do resultado
# (contato/tce_mg.py, _FILA_DO_RELOGIO), compara cada uma com os contratos do Portal (tabela publicacao, fonte pncp) e
# grava o resultado na própria linha, então a chamada seguinte já começa no que falta. Cada consulta tem teto de 10 s
# (TETO_DA_COMPARACAO_MS) e a função tem 15 s, então uma chamada termina antes da seguinte, e nenhuma consulta fica
# rodando no banco depois que a função para (o que fechou as conexões do banco em 12/12/2026 às 14:58, com 8 ondas de
# 500 linhas ao mesmo tempo). Saída: as quatro colunas da comparação em contrato_do_tribunal_de_contas_de_minas. Com a
# fila vazia, a chamada lê o índice e volta com zero. Nenhum modelo de linguagem é chamado: a comparação é regra de
# CNPJ, data, valor e palavras do objeto.

locals {
  arn_da_funcao_banco   = "arn:aws:lambda:${var.regiao}:${local.conta}:function:${var.funcao_banco}"
  com_comparacao_tce_mg = local.com_laco && var.funcao_banco != ""
}

resource "aws_scheduler_schedule" "comparacao_tce_mg" {
  count                        = local.com_comparacao_tce_mg ? 1 : 0
  name                         = "${var.prefixo}-comparacao-tce-mg"
  description                  = "Chama a comparacao dos contratos do TCE-MG com o Portal, uma fatia por vez"
  schedule_expression          = var.ritmo_comparacao_tce_mg
  schedule_expression_timezone = "America/Sao_Paulo"
  state                        = var.comparacao_tce_mg_ligada ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = local.arn_da_funcao_banco
    role_arn = aws_iam_role.relogio[0].arn
    input = jsonencode({
      op     = "contratos_do_tribunal.comparar_com_o_portal"
      limite = var.limite_comparacao_tce_mg
    })

    retry_policy {
      maximum_retry_attempts = 0
    }
  }

  depends_on = [aws_iam_role_policy.relogio]
}
