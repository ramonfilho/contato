# O banco do piloto de compras da Prefeitura de Contagem (18/12/2026). Entrada: nada, o banco nasce vazio, e as
# tabelas vêm num passo posterior. O que acontece: o RDS cria uma instância PostgreSQL 16 só dela, separada do
# contato-venda (o banco da captação), na mesma rede padrão e no mesmo grupo de sub-redes. A senha mestra é gerida
# pelo próprio RDS (fica no Secrets Manager), e nenhum segredo passa pelo Terraform nem por arquivo. Saída: a
# instância compras-piloto, sem acesso público, com um grupo de segurança sem nenhuma regra de entrada. Ligar funções
# ao banco é um passo à parte.
# Custo: US$ 25,66 por mês, autorizado pelo Ramon em 18/12/2026 ("Pode criar o banco de dados.").

variable "banco_compras_piloto" {
  description = "O identificador da instância RDS do piloto de compras de Contagem."
  type        = string
  default     = "compras-piloto"
}

variable "versao_postgres_compras_piloto" {
  description = "A versão do PostgreSQL do banco do piloto, a mesma versão menor do contato-venda (16.15 em 18/12/2026)."
  type        = string
  default     = "16.15"
}

resource "aws_security_group" "banco_compras_piloto" {
  name        = "${var.banco_compras_piloto}-db"
  description = "Postgres do piloto de compras de Contagem: nenhuma regra de entrada ate a ligacao das funcoes"
  vpc_id      = data.aws_vpc.padrao.id

  tags = {
    instancia = "compras-piloto"
  }
}

resource "aws_db_instance" "compras_piloto" {
  identifier     = var.banco_compras_piloto
  engine         = "postgres"
  engine_version = var.versao_postgres_compras_piloto
  instance_class = "db.t4g.micro"

  allocated_storage = 20
  storage_type      = "gp3"
  storage_encrypted = true
  # Sem max_allocated_storage: o disco não cresce sozinho.

  db_name  = "compras"
  username = "compras_admin"
  port     = 5432
  # A senha mestra fica a cargo do RDS (Secrets Manager). O Terraform nunca a vê.
  manage_master_user_password = true

  multi_az               = false
  publicly_accessible    = false
  db_subnet_group_name   = "default"
  vpc_security_group_ids = [aws_security_group.banco_compras_piloto.id]

  backup_retention_period = 7
  deletion_protection     = true
  skip_final_snapshot     = false
  # O nome do último retrato nasce junto da exclusão, que a proteção acima já barra.
  final_snapshot_identifier = "${var.banco_compras_piloto}-final"
  copy_tags_to_snapshot     = true

  auto_minor_version_upgrade   = true
  performance_insights_enabled = false
  monitoring_interval          = 0

  tags = {
    instancia = "compras-piloto"
  }
}
