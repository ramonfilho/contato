# O e-mail das dúvidas da classificação (13/12/2026). Palavras do Ramon, 13/12/2026 às 18:42:21: "faz as dúvidas
# chegarem para a pessoa por e-mail". Entrada: a mensagem que a rodada das dúvidas (carga_mapa/duvidas.py, de carona
# na função da conferência de prorrogação, às 08:45 de Brasília) publica neste tópico quando há dúvida aberta. O que
# acontece: o SNS entrega a mensagem a quem assina o tópico. Saída: um e-mail por dia com dúvida, com a lista das
# contagem das dúvidas, o link da planilha e como responder. A resposta volta pela planilha (abaixo).
#
# O tópico é só das dúvidas, separado do tópico dos alarmes (alerta.tf), para a pessoa das dúvidas poder ser outra.
# Quem recebe é var.email_das_duvidas, e vazio quer dizer o mesmo endereço dos alarmes (var.email_alerta). Trocar a
# pessoa é mudar esse valor só: ele chega pelo segredo EMAIL_DAS_DUVIDAS do repositório no GitHub, que o workflow da
# publicação passa ao plano, e por isso o endereço novo não entra em arquivo nenhum.
#
# A inscrição só vale depois do clique no link do e-mail "AWS Notification - Subscription Confirmation" que a AWS
# manda para o endereço. Antes do clique a publicação no tópico dá certo e ninguém recebe, e isso a função não
# enxerga: a conferência é o comando do passo a passo em docs/runbook.md.
#
# Custo: o tópico não cobra, e o SNS dá 1.000 e-mails por mês sem custo. Um e-mail por dia são uns 30 por mês.

variable "email_das_duvidas" {
  description = "Quem recebe o e-mail diário das dúvidas da classificação (duvidas.tf). Vazio é o mesmo endereço dos alarmes (email_alerta). O valor vem do segredo EMAIL_DAS_DUVIDAS do repositório, pelo workflow da publicação, e nunca fica escrito aqui. A inscrição só vale depois do clique no link de confirmação que a AWS manda para o endereço."
  type        = string
  default     = ""
  sensitive   = true
}

resource "aws_sns_topic" "duvidas" {
  name = "${var.prefixo}-duvidas-da-classificacao"
}

resource "aws_sns_topic_subscription" "duvidas_email" {
  topic_arn = aws_sns_topic.duvidas.arn
  protocol  = "email"
  endpoint  = var.email_das_duvidas != "" ? var.email_das_duvidas : var.email_alerta
}

# A planilha das dúvidas (14/12/2026). Decisão do Ramon de 14/12/2026 às 09:01: "Quero link com arquivo xlsx no Google
# Sheets, em que é possível digitar a classificação em uma linha na planilha." Entrada: o id da planilha e o nome do
# parâmetro cifrado com a chave da conta de serviço do Google. O que acontece: a função da conferência
# (prorrogacao.tf) recebe os dois nomes no ambiente e lê o parâmetro em tempo de execução, pelo papel do laço (laco.tf,
# regra LeAChaveDaPlanilhaDasDuvidas). Saída: a rodada das dúvidas lê as respostas na planilha e regrava a aba das
# abertas (carga_mapa/planilha_das_duvidas.py). O Terraform não cria o parâmetro nem lê o valor: quem grava a chave é o
# comando do passo a passo em docs/runbook.md. Sem o parâmetro, a rodada segue só com os lotes e os arquivos, e avisa
# no resumo. A planilha precisa estar compartilhada, como editor, com o e-mail da conta de serviço.

variable "planilha_das_duvidas" {
  description = "O id da planilha do Google onde a pessoa responde as dúvidas da classificação (o trecho entre /d/ e /edit do link). Vazio desliga a planilha, e a rodada segue só com os lotes e os arquivos."
  type        = string
  default     = "1nIjxYUJVFi-QXEgKYnapG2msrnxCq4encoTmyoa5Hl0"
}

variable "parametro_da_planilha_das_duvidas" {
  description = "O nome do parâmetro do SSM (SecureString) com o JSON da chave da conta de serviço do Google que lê e grava a planilha das dúvidas, no padrão /contato/<instancia>/<nome>. O Terraform só passa o nome à função e monta o ARN da permissão de leitura, e nunca lê o valor."
  type        = string
  default     = "/contato/venda/google_planilhas_conta_de_servico"
}
