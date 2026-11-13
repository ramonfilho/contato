variable "regiao" {
  description = "A região da conta. O banco contato-venda está na Virgínia (Ramon, 05/11/2026: \"Vamos deixar em Virgínia mesmo.\")."
  type        = string
  default     = "us-east-1"
}

variable "prefixo" {
  description = "O começo do nome de todo recurso desta pasta."
  type        = string
  default     = "carga-mapa"
}

variable "intervalo_pncp_minutos" {
  description = "De quantos em quantos minutos o relógio chama o laço do PNCP. 15 é a decisão 4 do escopo, e 1 é o laço minuto a minuto, que custa perto de US$ 1,00 a mais por mês."
  type        = number
  default     = 15

  validation {
    condition     = var.intervalo_pncp_minutos >= 1 && var.intervalo_pncp_minutos <= 60 && floor(var.intervalo_pncp_minutos) == var.intervalo_pncp_minutos
    error_message = "O intervalo é um número inteiro de 1 a 60 minutos."
  }
}

variable "laco_ligado" {
  description = "false cria o relógio desligado, para ligar depois."
  type        = bool
  default     = true
}

variable "modalidades_pncp" {
  description = "Os códigos de modalidade que o laço lê, separados por vírgula. 8 é dispensa."
  type        = string
  default     = "8"
}

variable "rota_pncp" {
  description = "publicacao (só compra nova) ou atualizacao (compra nova e compra alterada)."
  type        = string
  default     = "publicacao"

  validation {
    condition     = contains(["publicacao", "atualizacao"], var.rota_pncp)
    error_message = "A rota é publicacao ou atualizacao."
  }
}

variable "imagem_laco_uri" {
  description = "O endereço da imagem Docker do laço no ECR, com a etiqueta. Vazio na primeira aplicação, porque o repositório nasce antes da imagem."
  type        = string
  default     = ""
}

variable "imagem_fontes_uri" {
  description = "O endereço da imagem Docker da varredura (pacote contato, carga_mapa e dbt) no ECR. Vazio na primeira aplicação."
  type        = string
  default     = ""
}

variable "dias_de_log" {
  description = "Quantos dias o CloudWatch guarda cada log."
  type        = number
  default     = 14
}

variable "nome_sg_banco" {
  description = "O nome do grupo de segurança do RDS, criado na tarefa 2."
  type        = string
  default     = "contato-venda-db"
}

variable "parametro_banco_url" {
  description = "O nome do parâmetro do SSM (SecureString) com a URL do banco, criado na tarefa 3. O Terraform só monta o ARN com o nome e nunca lê o valor."
  type        = string
  default     = "/contato/venda/banco_url"
}

variable "hora_diaria_utc" {
  description = "A hora UTC da varredura diária. 9 é 06:00 em Brasília."
  type        = number
  default     = 9
}

variable "dia_mensal" {
  description = "O dia do mês em que a Receita e o TSE rodam."
  type        = number
  default     = 16
}
