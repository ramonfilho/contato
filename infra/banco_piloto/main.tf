# A rede e o banco do piloto. O cabeçalho de versions.tf diz o que esta pasta faz e por que ela é do administrador.

data "aws_vpc" "padrao" {
  default = true
}

# A sub-rede padrão da zona do banco, onde as duas funções criam a interface de rede delas.
data "aws_subnets" "zona" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.padrao.id]
  }

  filter {
    name   = "default-for-az"
    values = ["true"]
  }

  filter {
    name   = "availability-zone"
    values = [var.zona]
  }
}

# ---------- os dois grupos de segurança ----------

resource "aws_security_group" "banco" {
  name        = "${var.banco}-db"
  description = "Postgres do piloto de compras: recebe so das funcoes do piloto, na porta 5432"
  vpc_id      = data.aws_vpc.padrao.id
}

resource "aws_security_group" "funcoes" {
  name        = "contato-${var.instancia}-banco-lambda"
  description = "Funcoes do piloto de compras que abrem o banco: saem so para o banco, na porta 5432"
  vpc_id      = data.aws_vpc.padrao.id
}

resource "aws_vpc_security_group_ingress_rule" "banco_recebe_funcoes" {
  security_group_id            = aws_security_group.banco.id
  description                  = "Postgres para as funcoes do piloto"
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
  referenced_security_group_id = aws_security_group.funcoes.id
}

# O Terraform tira a saída livre que a AWS põe em todo grupo novo, e por isso a única saída das funções é esta.
resource "aws_vpc_security_group_egress_rule" "funcoes_saem_para_o_banco" {
  security_group_id            = aws_security_group.funcoes.id
  description                  = "Saida so para o Postgres do piloto"
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
  referenced_security_group_id = aws_security_group.banco.id
}

# ---------- as duas senhas ----------

# Letras e números, sem símbolo, para a senha entrar na URL sem codificação (o mesmo jeito da senha do contato-venda,
# em scripts/aws/criar_banco_rds.sh). O valor fica só no estado desta pasta e na configuração das funções.
resource "random_password" "dono" {
  length  = 32
  special = false
}

resource "random_password" "restrito" {
  length  = 32
  special = false
}

# ---------- o banco ----------

resource "aws_db_instance" "compras_piloto" {
  identifier     = var.banco
  engine         = "postgres"
  engine_version = var.versao_postgres
  instance_class = var.classe

  allocated_storage = 20
  storage_type      = "gp3"
  storage_encrypted = true
  # Sem max_allocated_storage: o disco não cresce sozinho.

  db_name  = var.nome_do_banco
  username = var.usuario_dono
  password = random_password.dono.result
  port     = 5432

  multi_az               = false
  availability_zone      = var.zona
  publicly_accessible    = false
  db_subnet_group_name   = "default"
  vpc_security_group_ids = [aws_security_group.banco.id]

  backup_retention_period = 7
  deletion_protection     = true
  skip_final_snapshot     = false
  # O nome do último retrato nasce junto da exclusão, que a proteção acima já barra.
  final_snapshot_identifier = "${var.banco}-final"
  copy_tags_to_snapshot     = true

  auto_minor_version_upgrade   = true
  performance_insights_enabled = false
  monitoring_interval          = 0

  tags = {
    instancia = var.banco
  }

  lifecycle {
    prevent_destroy = true
  }
}

locals {
  porta_e_banco = "${aws_db_instance.compras_piloto.address}:5432/${var.nome_do_banco}"
  url_do_dono   = "postgresql://${var.usuario_dono}:${random_password.dono.result}@${local.porta_e_banco}"
  url_restrita  = "postgresql://${var.usuario_restrito}:${random_password.restrito.result}@${local.porta_e_banco}"
  variavel_url  = "CONTATO_${upper(var.instancia)}_BANCO_URL"
}
