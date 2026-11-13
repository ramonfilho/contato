# A carga do mapa público na AWS. Nada aqui foi aplicado: a regra do Ramon é que nenhum recurso nasce na AWS sem o
# custo na frente e o "pode criar" dele. O que este código cria e quanto custa está no README.md da pasta de cima.
terraform {
  required_version = ">= 1.9"

  # O estado fica fora do repositório e fora da sala, para não sumir quando a sala é removida. O caminho entra no
  # init: terraform init -backend-config="path=$HOME/sistemas/carga_mapa/terraform.tfstate"
  backend "local" {}

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    # O provedor awscc (Cloud Control) entra só pelo fluxo do Airflow sem servidor (MWAA Serverless), que o provedor
    # aws 6.73 ainda não tem como recurso.
    awscc = {
      source  = "hashicorp/awscc"
      version = "~> 1.0"
    }
  }
}

provider "aws" {
  region = var.regiao

  default_tags {
    tags = {
      projeto = "captacao"
      peca    = "carga-mapa"
      criado  = "terraform"
    }
  }
}

provider "awscc" {
  region = var.regiao
}
