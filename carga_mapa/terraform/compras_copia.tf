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
# o papel dela e o grupo de log. O papel só tem InvokeFunction nessas duas funções, mais o log e, desde 22/12/2026, o
# InvokeModel do modelo de vetores da busca por sentido (Titan Text Embeddings V2), que a mesma noite chama para as compras novas. Nada muda no banco contato-venda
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

  # O vetor de sentido de cada compra nova (item 0.1.4, Decisão 91 de 22/12/2026, contato/vetor_de_sentido.py): só o InvokeModel e só o
  # modelo de vetores da Amazon (local.arn_modelo_de_sentido, em compras_tela.tf). O teto dos serviços já libera bedrock:InvokeModel*.
  statement {
    sid       = "VetorDeSentidoDasCompras"
    actions   = ["bedrock:InvokeModel"]
    resources = [local.arn_modelo_de_sentido]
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
      CONTATO_INSTANCIA = "compras"
    }
  }

  depends_on = [aws_cloudwatch_log_group.compras_copia, aws_iam_role_policy.compras_copia]
}

# A cópia repete uma vez (21/12/2026). Sem repetição, uma falha numa noite atrasava as compras do dia em 24 horas (o edital
# lido umas 49 horas depois). A conta do pior caso: 1a rodada às 23:50 com 600 s termina às 00:00, a Lambda espera cerca de
# 1 minuto para repetir (até 2 minutos, com folga), a 2a rodada começa às 00:02 e termina às 00:12, e o leitor único roda às
# 00:30: sobram 18 minutos (o mínimo exigido é 10). O alarme de erro (alerta.tf, funcoes_com_alarme_de_erro) avisa já na primeira falha, sem esperar a repetição.
resource "aws_lambda_function_event_invoke_config" "compras_copia_repeticao" {
  function_name          = aws_lambda_function.compras_copia.function_name
  maximum_retry_attempts = 1
}
