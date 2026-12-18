# A carga do mapa público na AWS. Nada aqui foi aplicado: a regra do Ramon é que nenhum recurso nasce na AWS sem o
# custo na frente e o "pode criar" dele. O que este código cria e quanto custa está no README.md da pasta de cima.
terraform {
  # O use_lockfile (a trava do estado no próprio S3, sem tabela no DynamoDB) existe desde o Terraform 1.10.
  required_version = ">= 1.10"

  # O estado fica num bucket do S3 só dele desde 08/12/2026 (criado em infra/github), para o workflow de publicação
  # do GitHub (.github/workflows/publica.yml) ler e gravar o mesmo estado que o Mac. Até essa data ele ficava no
  # arquivo ~/sistemas/carga_mapa/terraform.tfstate do Mac. O bucket entra no init, porque o nome dele leva o número
  # da conta: terraform init -backend-config="bucket=captacao-terraform-estado-<conta>"
  backend "s3" {
    key          = "carga_mapa/terraform.tfstate"
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true
  }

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
    # O provedor random sorteia a senha do dono do banco do piloto de compras (banco_compras_piloto.tf), sem chamar a
    # AWS e sem custo.
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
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
