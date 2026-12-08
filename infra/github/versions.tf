# O vínculo entre o GitHub e a AWS: o provedor OIDC, o papel que o workflow de publicação assume e o bucket do estado
# do Terraform. Esta pasta é um Terraform à parte do carga_mapa/terraform, e só roda com login de administrador.
# O motivo da separação: o papel do GitHub não consegue mudar as próprias permissões, porque nada daqui está no
# Terraform que ele aplica nem no nome que ele alcança (carga-mapa-*). O passo a passo está no README.md desta pasta.
terraform {
  # O use_lockfile (a trava do estado no próprio S3, sem tabela no DynamoDB) existe desde o Terraform 1.10.
  required_version = ">= 1.10"

  # O bucket entra no init, porque o nome dele leva o número da conta:
  #   terraform init -backend-config="bucket=captacao-terraform-estado-<conta>"
  backend "s3" {
    key          = "infra_github/terraform.tfstate"
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true
  }

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region = var.regiao

  default_tags {
    tags = {
      projeto = "captacao"
      peca    = "publicacao-github"
      criado  = "terraform"
    }
  }
}
