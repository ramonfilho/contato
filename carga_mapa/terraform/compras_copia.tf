# A cópia noturna dos contratos e das compras do cliente para o banco do piloto de compras (passo 8, 18/12/2026, e item 0.1.14,
# 20/12/2026: desde então ela traz também as compras dos órgãos da lista do cliente, tiradas da lista que a captação lê do Brasil
# inteiro, e o leitor de compras do portal federal deixou de ter relógio, ver compras_leitor.tf).
# Entrada: o zip do piloto (o mesmo das funções do banco, scripts/aws/montar_pacote_lambda.sh compras) e os nomes das duas
# funções que ela chama. O que acontece: a função do banco do piloto e a da captação (contato-venda-banco) ficam as duas na
# rede privada, e uma não alcança a outra. Endpoint de VPC e NAT são recursos pagos e não entram. Por isso esta função
# pequena fica FORA da rede privada, sem banco e sem segredo: lê da contato-venda-banco (operações contratos.ler_do_cliente e
# compras.ler_do_cliente, só leitura, em páginas) e grava pela carga-mapa-compras-banco (operações contratos_do_cliente.gravar e
# compras_do_cliente.gravar). O relógio das 23:50 de
# Brasília (compras_funcoes.tf, aws_scheduler_schedule.compras_rotinas) chama esta função. Às 23:50 fica o corte: o que a captação lê depois dele entra na noite seguinte. Saída: a função carga-mapa-compras-copia,
# o papel dela e o grupo de log. O papel só tem InvokeFunction nessas duas funções, mais o log e, desde 22/12/2026, a
# chamada à função do modelo aberto da busca por sentido (compras_sentido.tf, Decisão 118), que a mesma noite chama para as compras novas. Desde
# 24/12/2026 ela também toca a tela, a busca em outros órgãos e a função da captação (compras_toque.tf). Nada muda no banco contato-venda
# nem nos recursos de Terraform dele: a função da captação só é nomeada aqui.

locals {
  nome_compras_copia = "${var.prefixo}-compras-copia"
}

data "aws_iam_policy_document" "compras_copia" {
  statement {
    sid       = "Log"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.compras_copia.arn}:*"]
  }

  # Os ARNs saem dos nomes fixos, sem depender dos recursos de outras peças (a da captação nem é desta pasta).
  statement {
    sid       = "ChamaOBancoDoPiloto"
    actions   = ["lambda:InvokeFunction"]
    resources = ["arn:aws:lambda:${var.regiao}:${local.conta}:function:${local.nome_compras_banco}"]
  }

  # A leitura da captação: a mesma variável que o laço do PNCP usa (vazia, a função não tem de onde ler).
  dynamic "statement" {
    for_each = var.funcao_banco == "" ? [] : [var.funcao_banco]
    content {
      sid       = "ChamaACaptacao"
      actions   = ["lambda:InvokeFunction"]
      resources = ["arn:aws:lambda:${var.regiao}:${local.conta}:function:${statement.value}"]
    }
  }

  # O vetor de sentido de cada compra nova (item 0.1.4, Decisões 91 e 118 de 22/12/2026, contato/vetor_de_sentido.py): só a chamada à
  # função do modelo aberto (compras_sentido.tf).
  statement {
    sid       = "VetorDeSentidoDasCompras"
    actions   = ["lambda:InvokeFunction"]
    resources = [local.arn_compras_sentido]
  }

  # O toque que mantém cópias acordadas de cada função que o servidor espera (contato/copias_do_sentido.py, Decisão 266 de 24/12/2026). A do banco do
  # piloto, a da captação e a do modelo já estão acima.
  statement {
    sid     = "AcordaATelaEOsOutrosOrgaos"
    actions = ["lambda:InvokeFunction"]
    resources = [
      "arn:aws:lambda:${var.regiao}:${local.conta}:function:${local.nome_compras_tela}",
      "arn:aws:lambda:${var.regiao}:${local.conta}:function:${local.nome_compras_edital_de_fora}",
    ]
  }

  # O aviso de lentidão (contato/aviso_de_lentidao.py, 27/12/2026): lê só o registro da tela, o do banco e o desta função, onde anota até quando cala, e manda o e-mail pelo tópico que já existe.
  statement {
    sid       = "LeOQueFicouLento"
    actions   = ["logs:FilterLogEvents"]
    resources = [for g in [aws_cloudwatch_log_group.compras_tela, aws_cloudwatch_log_group.compras_banco, aws_cloudwatch_log_group.compras_copia] : "${g.arn}:*"]
  }
  statement {
    sid       = "MandaOAvisoDeLentidao"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.alerta.arn]
  }
}

resource "aws_iam_role" "compras_copia" {
  name                 = local.nome_compras_copia
  assume_role_policy   = data.aws_iam_policy_document.lambda_assume.json
  permissions_boundary = local.teto_dos_servicos
}

resource "aws_iam_role_policy" "compras_copia" {
  name   = "chama-a-captacao-e-o-banco-do-piloto"
  role   = aws_iam_role.compras_copia.id
  policy = data.aws_iam_policy_document.compras_copia.json
}

resource "aws_cloudwatch_log_group" "compras_copia" {
  name              = "/aws/lambda/${local.nome_compras_copia}"
  retention_in_days = var.dias_de_log
}

resource "aws_lambda_function" "compras_copia" {
  function_name = local.nome_compras_copia
  role          = aws_iam_role.compras_copia.arn
  runtime       = "python3.13"
  handler       = "contato.lambdas.compras_copia.handler"
  architectures = ["arm64"]
  memory_size   = 256
  timeout       = 600 # a comparação (até 90 s), a leitura dos contratos (até 150 s), a gravação (até 30 s) e a leitura das compras (até 90 s), cada pedido com até 30 s a mais

  filename         = var.pacote_compras_zip
  source_code_hash = filebase64sha256(var.pacote_compras_zip)

  environment {
    variables = {
      CONTATO_INSTANCIA         = "compras"
      CONTATO_FUNCAO_DO_SENTIDO = local.nome_compras_sentido
      CONTATO_TOPICO_DO_ALERTA  = aws_sns_topic.alerta.arn # o aviso de lentidão (contato/aviso_de_lentidao.py)
    }
  }

  depends_on = [aws_cloudwatch_log_group.compras_copia, aws_iam_role_policy.compras_copia]
}

# A AWS não repete a cópia (23/12/2026, item 0.1.18). De 21 a 23/12/2026 ela repetia uma vez, e o mesmo erro rodava de novo inteiro: foram 16
# rodadas em 6 noites que falharam pela mesma consulta. O erro passageiro agora é tentado de novo dentro da rodada, só no pedido que falhou,
# até 3 vezes, com pausa de 2, 4 e 8 s (carga_mapa/rodada.py), e o alarme de erro (alerta.tf) avisa na primeira falha da rodada.
# A rodada das 23:50 termina no máximo às 00:00, e o leitor único roda às 00:30.
resource "aws_lambda_function_event_invoke_config" "compras_copia_repeticao" {
  function_name          = aws_lambda_function.compras_copia.function_name
  maximum_retry_attempts = 0
}
