# O toque que mantém acordadas a tela, o banco e, desde 22/12/2026, o modelo da busca por sentido do piloto de compras (20/12/2026).
# Entrada: o agendador da AWS (EventBridge Scheduler), a cada 5 minutos, um evento por função.
# O que acontece: a tela responde {"toque": "ok"} e o banco responde ok("toque"), antes de qualquer checagem de login, de repasse ou de
# banco (e_toque em contato/toque.py). Nada é gravado e o banco não é aberto.
# Saída: o container de cada função fica vivo entre as visitas, e a partida a frio (cerca de 1,4 s na tela e 1 s no banco, medida
# nos registros de 20/12/2026) deixa de cair na primeira página depois de um intervalo. Sem instância reservada, sem custo fixo.
# O terceiro relógio mantém 5 cópias acordadas do modelo (compras_sentido.tf, Decisão 202, 23/12/2026) e, desde 24/12/2026 (Decisão 266), também da tela,
# do banco e da busca em outros órgãos. O agendador chama a função da cópia noturna, que manda os 5 toques juntos a cada função, uma função depois da outra
# (contato/copias_do_sentido.py): cinco relógios soltos não sairiam no mesmo instante e cairiam na mesma cópia. A função do banco da captação, que a aba
# Fornecedores espera, fica com 4. Esses toques deixam a cópia pronta, e o do
# banco abre a conexão e lê as compras, sem gravar. Os relógios da tela e do banco continuam: se o terceiro parar, uma cópia de cada segue acordada.
# A mesma política do relógio (compras_funcoes.tf) deixa o papel chamar as três funções.

locals {
  toques_compras = {
    tela    = { funcao = aws_lambda_function.compras_tela.arn, evento = { toque = "compras" } }
    banco   = { funcao = aws_lambda_function.compras_banco.arn, evento = { op = "toque" } }
    sentido = { funcao = aws_lambda_function.compras_copia.arn, evento = { op = "copias_do_sentido.acordar" } }
  }
}

resource "aws_scheduler_schedule" "compras_toque" {
  for_each            = local.toques_compras
  name                = "${var.prefixo}-compras-toque-${each.key}"
  description         = "Toque a cada 5 minutos na função ${each.key} do piloto de compras: mantém a função acordada, sem gravar"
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
