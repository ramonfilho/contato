variable "regiao" {
  description = "A região do banco do piloto, a mesma da captação."
  type        = string
  default     = "us-east-1"
}

variable "zona" {
  description = "A zona de disponibilidade do banco e das funções. É a mesma do contato-venda, para a função e o banco ficarem na mesma zona."
  type        = string
  default     = "us-east-1d"
}

variable "banco" {
  description = "O identificador da instância RDS do piloto de compras de Contagem."
  type        = string
  default     = "compras-piloto"
}

variable "versao_postgres" {
  description = "A versão do PostgreSQL do banco do piloto, a mesma versão menor do contato-venda (16.15 em 18/12/2026)."
  type        = string
  default     = "16.15"
}

variable "classe" {
  description = "O tamanho da instância. A db.t4g.micro custa US$ 13,98 por mês e sobe para a db.t4g.small (US$ 25,66) se ficar lenta (entrada 1073 do registro)."
  type        = string
  default     = "db.t4g.micro"
}

variable "nome_do_banco" {
  description = "O nome do banco dentro da instância."
  type        = string
  default     = "compras"
}

variable "usuario_dono" {
  description = "O usuário dono do banco, o mestre da instância. Só a função da migração usa."
  type        = string
  default     = "compras_admin"
}

variable "usuario_restrito" {
  description = "O usuário restrito que a função do banco usa. Quem cria esse usuário no Postgres é a primeira migração do piloto, com a senha que a função da migração recebe."
  type        = string
  default     = "compras_app"
}

variable "instancia" {
  description = "O nome da instância do contato que as funções carregam (instancias/compras.toml). A variável da URL é CONTATO_<INSTANCIA>_BANCO_URL."
  type        = string
  default     = "compras"
}

variable "teto_dos_servicos" {
  description = "O teto de permissão (permissions boundary) que os papéis das funções recebem, o mesmo dos papéis da captação."
  type        = string
  default     = "captacao-teto-dos-servicos"
}

variable "dias_de_log" {
  description = "Quantos dias o CloudWatch guarda cada log."
  type        = number
  default     = 14
}
