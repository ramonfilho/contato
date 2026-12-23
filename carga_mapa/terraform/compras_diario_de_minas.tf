# O repasse do pedido ao Diário Oficial de Contas do TCE-MG a partir de São Paulo (item 0.1.11, Decisão 174 do Ramon, 23/12/2026: "174: sim").
# Entrada: um pedido por chamada, vindo da leitura das 00:30 (contato/atualizacao_da_noite.py), que continua em us-east-1. O diário recusa a
# nuvem dos Estados Unidos com HTTP 403 e respondeu 200 a São Paulo no teste de 23/12/2026, às 11:50.
# O que acontece: a função faz o pedido ao diário e devolve a resposta na própria chamada (contato/repasse_do_diario.py).
# Saída: a função carga-mapa-compras-diario-de-minas em sa-east-1 e o papel dela, sem nenhuma permissão. Ela não abre banco, não lê segredo,
# não guarda nada e não tem relógio. Também não tem grupo de log, porque o teto da publicação nega criar um fora de us-east-1: a falha dela
# chega à leitura da noite como erro da chamada, vira aviso e sai no e-mail da tarefa.
# Custo calculado (não medido): de US$ 0,05 a 0,13 por mês, já com o modelo que classifica as decisões. Parada, ela não custa nada.

variable "diario_do_tce_mg_por_sao_paulo" {
  description = "O pedido ao diário do TCE-MG sai pela função de São Paulo. Desligada, ele sai direto do contêiner, nos Estados Unidos, e a função fica parada."
  type        = bool
  default     = true
}

locals {
  regiao_sao_paulo     = "sa-east-1"
  nome_diario_de_minas = "${var.prefixo}-compras-diario-de-minas"
  arn_diario_de_minas  = "arn:aws:lambda:${local.regiao_sao_paulo}:${local.conta}:function:${local.nome_diario_de_minas}"
}

resource "aws_iam_role" "compras_diario_de_minas" {
  name                 = local.nome_diario_de_minas
  assume_role_policy   = data.aws_iam_policy_document.lambda_assume.json
  permissions_boundary = local.teto_dos_servicos
}

resource "aws_lambda_function" "compras_diario_de_minas" {
  region        = local.regiao_sao_paulo
  function_name = local.nome_diario_de_minas
  role          = aws_iam_role.compras_diario_de_minas.arn
  runtime       = "python3.13"
  handler       = "contato.repasse_do_diario.handler"
  architectures = ["arm64"]
  memory_size   = 256
  timeout       = 150 # acima dos 120 s que o leitor espera por um PDF, e abaixo dos 160 s que ele espera pela chamada

  filename         = var.pacote_compras_zip
  source_code_hash = filebase64sha256(var.pacote_compras_zip)
}
