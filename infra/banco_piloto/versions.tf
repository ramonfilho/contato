# O banco do piloto de compras da Prefeitura de Contagem e as duas funções que abrem esse banco (18/12/2026).
#
# Esta pasta é um Terraform à parte, como a infra/github, e só roda no Mac com login de administrador. A publicação do
# GitHub não aplica esta pasta e não lê o estado dela, então o papel github-publica-captacao e o teto dele continuam
# sem nenhuma ação de RDS, de rede ou de segredo.
#
# Entrada: o login de administrador (perfil ramon-admin) e a rede padrão da conta.
# O que acontece, num apply só:
#   1- dois grupos de segurança: o do banco, que só recebe na porta 5432 vindo do grupo das funções, e o das funções,
#      que só sai para o banco na porta 5432.
#   2- duas senhas de 32 letras e números, geradas pelo Terraform: a do usuário dono e a do usuário restrito.
#   3- a instância RDS compras-piloto, PostgreSQL 16.15, db.t4g.micro, sem acesso público, com a senha do dono.
#   4- as funções contato-compras-migracao e contato-compras-banco, dentro da rede privada, com a URL do banco na
#      variável de ambiente, como a captação já faz com a contato-venda-banco e a carga-mapa-migracao. Elas nascem
#      com um código provisório (provisorio.py) que só testa se a porta do banco responde. O código de verdade chega
#      depois pela publicação, que troca só o código, e o lifecycle das funções ignora essa troca.
# Saída: o banco no ar, as duas funções ligadas a ele e o endereço do banco (outputs.tf). Nenhuma senha sai na tela.
#
# Por que a URL fica na variável da função: dentro da rede privada a função não alcança o Secrets Manager nem o
# Parameter Store, porque a VPC padrão não tem NAT nem ponto de acesso, e o ponto de acesso é pago.
#
# Onde a senha fica: no estado desta pasta (bucket do estado, chave infra_banco_piloto/terraform.tfstate, privado e
# criptografado), que só o administrador lê, e na configuração das duas funções.
#
# Custo: US$ 13,98 por mês do banco (db.t4g.micro com 20 GB de gp3, sem IP público). As funções, os grupos e os logs
# ficam no plano gratuito. Autorização do Ramon em 18/12/2026 às 09:07:18: "Pode criar o banco de dados.", e às
# 09:16:06, sobre o tamanho: "Vamos do tamanho mínimo necessário. Então a gente cria no pequeno e vê."
terraform {
  # O use_lockfile (a trava do estado no próprio S3, sem tabela no DynamoDB) existe desde o Terraform 1.10.
  required_version = ">= 1.10"

  # O bucket entra no init, porque o nome dele leva o número da conta:
  #   terraform init -backend-config="bucket=captacao-terraform-estado-<conta>"
  backend "s3" {
    key          = "infra_banco_piloto/terraform.tfstate"
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true
  }

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.4"
    }
  }
}

provider "aws" {
  region = var.regiao

  default_tags {
    tags = {
      projeto = "compras-piloto"
      peca    = "banco-piloto"
      criado  = "terraform"
    }
  }
}
