# Os contratos do Tribunal de Contas de Minas na nuvem (12/12/2026): o relógio da comparação com o Portal. A agenda
# diária da carga é o fluxo das fontes fechadas do Airflow sem servidor, em fontes.tf (local.fluxos, na chave tcemg) e
# no YAML carga_mapa/fluxos/carga_tce_mg.yaml.tftpl.
#
# De 13 a 15/12/2026 o relógio ficou desligado, porque a comparação do arquivo inteiro já tinha cumprido o objetivo dela.
# Em 15/12/2026 o Ramon mandou ligar ("ligar"): desde esse dia o contrato suspeito espera o resultado da comparação
# antes de ir ao modelo, e com o relógio parado o suspeito novo esperaria o comando à mão.
#
# Desde 15/12/2026 o relógio chama a peça única da comparação entre fontes (contato/comparacao_entre_fontes.py), e não
# mais o comparador que morava no leitor do Tribunal. O recurso e as variáveis guardam o nome antigo, para o relógio
# que já existe na nuvem não ser apagado e criado de novo.
#
# Entrada: o relógio, no ritmo var.ritmo_comparacao_tce_mg (uma vez por noite, às 23:44, antes da
# cópia noturna do piloto de compras das 23:50, desde 23/12/2026). O que acontece: o EventBridge Scheduler
# chama a Lambda banco (var.funcao_banco) pelo papel do relógio (laco.tf, que ganha a permissão de chamar essa função),
# com a operação contratos.comparar_entre_fontes, o limite var.limite_comparacao_tce_mg e mais nada. Sem par e sem
# posição, a operação passa por todos os pares da lista de pares e pega só os contratos suspeitos de produto nosso (os
# de contrato_potencial) que ainda não têm resultado, então a chamada seguinte já começa no que falta. O resto de cada
# fonte não entra por aqui. Cada comando tem teto de 10 s no banco (TETO_DO_COMANDO_MS), a chamada inteira tem prazo
# de 13 s e a função tem 15 s, então uma chamada termina antes da seguinte, e nenhuma consulta fica rodando no banco
# depois que a função para (o que fechou as conexões do banco em 12/12/2026 às 14:58, com 8 ondas de 500 linhas ao
# mesmo tempo). Saída: uma linha por contrato em comparacao_do_contrato_com_outra_fonte, e as contagens da chamada numa
# linha do log da função do banco, que começa com "[contato-banco] contratos.comparar_entre_fontes". Com a fila vazia, a
# chamada volta com zero. Nenhum modelo de linguagem é chamado: a comparação é regra de CNPJ (ou de cidade e fornecedor,
# quando o órgão veio sem CNPJ), data, valor e palavras do objeto.

locals {
  arn_da_funcao_banco   = "arn:aws:lambda:${var.regiao}:${local.conta}:function:${var.funcao_banco}"
  com_comparacao_tce_mg = local.com_laco && var.funcao_banco != ""
}

resource "aws_scheduler_schedule" "comparacao_tce_mg" {
  count                        = local.com_comparacao_tce_mg ? 1 : 0
  name                         = "${var.prefixo}-comparacao-tce-mg"
  description                  = "Chama a comparacao entre fontes dos contratos suspeitos, uma fatia por vez"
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
      op     = "contratos.comparar_entre_fontes"
      limite = var.limite_comparacao_tce_mg
    })

    retry_policy {
      maximum_retry_attempts = 0
    }
  }

  depends_on = [aws_iam_role_policy.relogio]
}
