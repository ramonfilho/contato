# A tela do piloto de compras de Contagem na nuvem (18/12/2026): login e painel do plano anual (contato/tela_do_piloto.py).
# Entrada: o zip da tela (scripts/aws/montar_pacote_lambda.sh tela), o nome da função do banco do piloto
# (carga-mapa-compras-banco, criada em compras_funcoes.tf) e o segredo do repasse, que vem do segredo do repositório no
# GitHub. O que acontece: o Terraform cria a função carga-mapa-compras-tela, sorteia o segredo que assina a sessão do login
# (CONTATO_TELA_SEGREDO, como sorteia a senha do banco do piloto) e dá à função um endereço https próprio (function URL).
# Saída: o endereço (output compras_tela_endereco), para a função do Cloudflare Pages repassar o caminho /prefeituras/compras/.
#
# O nome da função é fixo. A permissão da publicação (infra/github, regra EnderecoDaTelaDoPiloto) só cria o endereço para
# carga-mapa-compras-tela. A função fica FORA da rede privada: dentro dela não haveria saída para a API da Lambda, e a tela
# precisa chamar a função do banco. Ela chama só a carga-mapa-compras-banco (a regra do papel abaixo), nunca abre o banco. Desde
# 22/12/2026 ela chama também a função do modelo de vetores (compras_sentido.tf, Decisão 118), só na operação direta da busca por sentido, e o juiz dessa busca (Decisão 110),
# o Claude Haiku 5.5 pela API da Anthropic, com a chave lida do parâmetro cifrado da leitura diária (o mesmo da leitura_do_modelo.tf).
#
# O endereço abre sem login da AWS. Quem protege é o cabeçalho x-repasse-bring: o site o acrescenta ao repassar, a tela
# compara com CONTATO_TELA_REPASSE e responde 403 a quem não o traz. O Terraform não lê parâmetro do SSM e nenhum segredo
# fica em arquivo: o do repasse entra por variável sensível (TF_VAR_tela_segredo_do_repasse), o da sessão nasce aqui.

locals {
  nome_compras_tela          = "${var.prefixo}-compras-tela"
  nome_compras_banco_da_tela = "${var.prefixo}-compras-banco"
}

variable "pacote_tela_zip" {
  description = "O caminho do zip da tela do piloto (scripts/aws/montar_pacote_lambda.sh tela), visto da pasta em que o terraform roda. O zip precisa existir antes do plano."
  type        = string
  default     = "../../dist/contato_lambda_tela_arm64.zip"
}

variable "tela_segredo_do_repasse" {
  description = "O segredo que o site manda no cabeçalho x-repasse-bring. Vem do segredo do repositório (CONTATO_TELA_REPASSE). Vazio quer dizer que a tela recusa todo pedido com 403."
  type        = string
  default     = ""
  sensitive   = true
}

variable "tela_caminho_base" {
  description = "O caminho do site em que a tela abre (o repasse do Cloudflare Pages preserva esse caminho)."
  type        = string
  default     = "/prefeituras/compras"
}

# O segredo que assina o cookie da sessão. Só tem letras e números, tem 48 caracteres (a tela exige pelo menos 32) e nunca sai da AWS.
resource "random_password" "tela_sessao" {
  length  = 48
  special = false
}

data "aws_iam_policy_document" "compras_tela" {
  statement {
    sid       = "Log"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.compras_tela.arn}:*"]
  }

  # A tela chama só a função do banco do piloto. O ARN sai do nome fixo, sem depender do recurso criado em compras_funcoes.tf (as duas peças entram na nuvem na mesma publicação ou em publicações diferentes).
  statement {
    sid       = "ChamaSoAFuncaoDoBancoDoPiloto"
    actions   = ["lambda:InvokeFunction"]
    resources = ["arn:aws:lambda:${var.regiao}:${local.conta}:function:${local.nome_compras_banco_da_tela}"]
  }
  # A busca por sentido (item 0.1.4, Decisão 91 de 22/12/2026): a operação direta base_de_leitura.buscar (contato/tela_do_piloto.py), que
  # só a API da Lambda alcança, com a permissão do IAM, calcula o vetor do pedido antes de chamar o banco, na função do modelo aberto (compras_sentido.tf, Decisão 118). Só essa função.
  statement {
    sid       = "VetorDeSentidoDoPedido"
    actions   = ["lambda:InvokeFunction"]
    resources = [local.arn_compras_sentido]
  }
  # O juiz da busca (contato/juiz_da_base_de_leitura.py, Decisão 110 de 22/12/2026): a tela lê só este parâmetro cifrado, e só lê. O
  # Terraform passa o nome à função (CONTATO_TELA_PARAMETRO_DO_JUIZ) e nunca o valor.
  statement {
    sid       = "LeAChaveDaAnthropicDoJuiz"
    actions   = ["ssm:GetParameter"]
    resources = ["arn:aws:ssm:${var.regiao}:${local.conta}:parameter${var.leitura_do_modelo_parametro_da_chave}"]
  }
  # O código de quem esqueceu a senha (contato/envio_de_email.py, Decisão 325 de 27/12/2026): a tela manda e-mail só com este remetente. O remetente, os registros do domínio
  # e a mesma permissão no teto dos serviços nascem do comando do administrador (scripts/aws/liga_o_email_da_senha.py), que roda antes da publicação.
  statement {
    sid       = "MandaOCodigoDaSenhaEsquecida"
    actions   = ["ses:SendEmail"]
    resources = ["arn:aws:ses:${var.regiao}:${local.conta}:identity/${local.dominio_do_remetente}"]
    condition {
      test     = "StringEquals"
      variable = "ses:FromAddress"
      values   = [local.remetente_da_tela]
    }
  }
  # A tela Custo de IA mostra quanto sobra do crédito da chave (contato/gasto_da_chave.py, situacao), pela mesma soma que manda os e-mails: a versão da chave, o parâmetro sem
  # segredo do crédito e a métrica do gasto. A leitura de métrica não aceita recurso mais estreito que "*".
  statement {
    sid       = "LeOCreditoDaChave"
    actions   = ["ssm:GetParameter"]
    resources = local.chave_e_credito
  }
  statement {
    sid       = "SomaOGastoDaChave"
    actions   = ["cloudwatch:GetMetricData"]
    resources = ["*"]
  }
}

locals {
  dominio_do_remetente = "acesso.bring-data.com" # o mesmo de scripts/aws/liga_o_email_da_senha.py e do teto dos serviços
  remetente_da_tela    = "sistema@${local.dominio_do_remetente}"
}

resource "aws_iam_role" "compras_tela" {
  name                 = local.nome_compras_tela
  assume_role_policy   = data.aws_iam_policy_document.lambda_assume.json
  permissions_boundary = local.teto_dos_servicos
}

resource "aws_iam_role_policy" "compras_tela" {
  name   = "chama-a-funcao-do-banco-do-piloto"
  role   = aws_iam_role.compras_tela.id
  policy = data.aws_iam_policy_document.compras_tela.json
}

resource "aws_cloudwatch_log_group" "compras_tela" {
  name              = "/aws/lambda/${local.nome_compras_tela}"
  retention_in_days = var.dias_de_log
}

resource "aws_lambda_function" "compras_tela" {
  function_name = local.nome_compras_tela
  role          = aws_iam_role.compras_tela.arn
  runtime       = "python3.13"
  handler       = "contato.tela_do_piloto.handler"
  architectures = ["arm64"]
  memory_size   = 1024 # era 256: o scrypt do login e a partida pesam em CPU, e a CPU da Lambda cresce com a memória (20/12/2026)
  timeout       = 30

  filename         = var.pacote_tela_zip
  source_code_hash = filebase64sha256(var.pacote_tela_zip)

  environment {
    variables = merge(local.escrita_da_compra, {
      CONTATO_TELA_SEGREDO      = sensitive(random_password.tela_sessao.result)
      CONTATO_TELA_REPASSE      = sensitive(var.tela_segredo_do_repasse)
      CONTATO_TELA_BASE         = var.tela_caminho_base
      CONTATO_TELA_FUNCAO_BANCO = local.nome_compras_banco_da_tela
      CONTATO_FUNCAO_DO_SENTIDO = local.nome_compras_sentido
      # a função das 3 compras de outros órgãos (compras_edital_de_fora.tf, que também dá à tela a permissão de chamá-la)
      CONTATO_TELA_FUNCAO_EDITAL_DE_FORA = local.nome_compras_edital_de_fora
      # a função que escreve os documentos da compra (compras_redator.tf, que também dá à tela a permissão de chamá-la). Desligada, o nome sai vazio, e a
      # página do documento deixa o botão de escrever apagado e diz por quê
      CONTATO_TELA_FUNCAO_REDATOR = var.redator_ligado ? local.nome_compras_redator : ""
      # a mesma função, para o estudo técnico e o termo de referência da escrita nova. A versão sem IA não chama o modelo, e por isso não depende de redator_ligado
      CONTATO_TELA_FUNCAO_DA_ESCRITA = var.escrita_da_compra == "sem_ia" || (var.escrita_da_compra == "agente_redator" && var.redator_ligado) ? local.nome_compras_redator : ""
      # o nome do parâmetro da chave do juiz, nunca o valor (contato/juiz_da_base_de_leitura.py, VARIAVEL_DO_PARAMETRO)
      CONTATO_TELA_PARAMETRO_DO_JUIZ = var.leitura_do_modelo_parametro_da_chave
      # quem manda o código da senha esquecida (contato/envio_de_email.py). Sem ele a tela não manda nada e diz a quem pedir ajuda
      CONTATO_TELA_REMETENTE = local.remetente_da_tela
      # o nome do parâmetro da chave que o redator usa, para a tela Custo de IA dizer quanto sobra do crédito
      CONTATO_TELA_PARAMETRO_DO_CREDITO = local.chave_do_redator
    })
  }

  depends_on = [aws_cloudwatch_log_group.compras_tela, aws_iam_role_policy.compras_tela]
}

# O endereço próprio da função, sem login da AWS. A recusa de quem não vem pelo site é do cabeçalho do repasse, dentro da tela.
resource "aws_lambda_function_url" "compras_tela" {
  function_name      = aws_lambda_function.compras_tela.function_name
  authorization_type = "NONE"
}

# Desde o fim de 2025 a AWS pede duas permissões para o endereço sem login abrir: a do endereço e a da chamada que vem por ele.
resource "aws_lambda_permission" "compras_tela_endereco" {
  statement_id           = "EnderecoPublico"
  action                 = "lambda:InvokeFunctionUrl"
  function_name          = aws_lambda_function.compras_tela.function_name
  principal              = "*"
  function_url_auth_type = "NONE"
}

resource "aws_lambda_permission" "compras_tela_chamada" {
  statement_id             = "ChamadaPeloEndereco"
  action                   = "lambda:InvokeFunction"
  function_name            = aws_lambda_function.compras_tela.function_name
  principal                = "*"
  invoked_via_function_url = true
}

output "compras_tela_endereco" {
  description = "O endereço https da tela do piloto, para o repasse do site das prefeituras. Não é segredo."
  value       = aws_lambda_function_url.compras_tela.function_url
}
