# O toque que mantém acordadas a tela e o banco do piloto de compras (20/12/2026).
# Entrada: o agendador da AWS (EventBridge Scheduler), a cada 5 minutos, um evento por função.
# O que acontece: a tela responde {"toque": "ok"} e o banco responde ok("toque"), antes de qualquer checagem de login, de repasse ou de
# banco (e_toque em contato/tela_do_piloto.py e em contato/lambdas/compras_banco.py). Nada é gravado e o banco não é aberto.
# Saída: o container de cada função fica vivo entre as visitas, e a partida a frio (cerca de 1,4 s na tela e 1 s no banco, medida
# nos registros de 20/12/2026) deixa de cair na primeira página depois de um intervalo. Sem instância reservada, sem custo fixo.
# A mesma política do relógio (compras_funcoes.tf) já deixa o papel chamar as duas funções.

locals {
  toques_compras = {
    tela  = { funcao = aws_lambda_function.compras_tela.arn, evento = { toque = "compras" } }
    banco = { funcao = aws_lambda_function.compras_banco.arn, evento = { op = "toque" } }
  }
}

resource "aws_scheduler_schedule" "compras_toque" {
  for_each            = local.toques_compras
  name                = "${var.prefixo}-compras-toque-${each.key}"
  description         = "Toque a cada 5 minutos na função ${each.key} do piloto de compras: responde sem abrir o banco e sem gravar"
  schedule_expression = "rate(5 minutes)"
  state               = var.toque_compras_ligado ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = each.value.funcao
    role_arn = aws_iam_role.compras_relogio.arn
    input    = jsonencode(each.value.evento)

    retry_policy {
      maximum_retry_attempts = 0
    }
  }

  depends_on = [aws_iam_role_policy.compras_relogio]
}
