variable "regiao" {
  description = "A região dos recursos da captação (a mesma do carga_mapa/terraform)."
  type        = string
  default     = "us-east-1"
}

variable "prefixo" {
  description = "O começo do nome dos recursos que o carga_mapa/terraform cria. O papel do GitHub só escreve em recurso com este começo."
  type        = string
  default     = "carga-mapa"
}

variable "repositorio" {
  description = "O repositório do GitHub que pode assumir o papel, no formato dono/nome."
  type        = string
  default     = "ramonfilho/contato"
}

variable "ramo" {
  description = "A única branch cujo workflow pode assumir o papel."
  type        = string
  default     = "main"
}

variable "nome_papel" {
  description = "O nome do papel que o workflow assume. Fica fora do prefixo carga-mapa de propósito, para o próprio papel não se alcançar."
  type        = string
  default     = "github-publica-captacao"
}

variable "nome_estado" {
  description = "O começo do nome do bucket do estado. O nome inteiro termina com o número da conta."
  type        = string
  default     = "captacao-terraform-estado"
}

variable "chave_estado" {
  description = "O objeto do bucket em que fica o estado do carga_mapa/terraform, o único que o papel do GitHub lê e grava."
  type        = string
  default     = "carga_mapa/terraform.tfstate"
}

variable "chave_estado_vinculo" {
  description = "O objeto do bucket em que fica o estado desta pasta, que a publicação lê e grava desde que passou a aplicá-la."
  type        = string
  default     = "infra_github/terraform.tfstate"
}

variable "dias_das_versoes_antigas" {
  description = "Por quantos dias o bucket guarda cada versão antiga do estado antes de apagar."
  type        = number
  default     = 90
}

# O repositório usa o sujeito imutável do GitHub: o token traz o nome do dono e o do repositório seguidos do número de
# cada um, que não muda quando o nome muda de mão. O valor vem do campo sub_claim_prefix de
# `gh api repos/<dono>/<repositório>/actions/oidc/customization/sub`.
variable "sujeito" {
  description = "Começo do sujeito (sub) do token OIDC do GitHub para este repositório, com os números do dono e do repositório"
  type        = string
  default     = "repo:ramonfilho@89781420/contato@1430086165"
}
