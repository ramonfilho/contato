# O banco do piloto de compras da Prefeitura de Contagem (18/12/2026, opção B do Ramon: "pacote do banco, opção B de
# bola."). A publicação cria e muda esta instância sozinha, com a política banco-do-piloto e o teto da publicação de
# infra/github, que o administrador aplica uma vez no Mac antes do merge.
#
# Entrada: nada, o banco nasce vazio. As tabelas vêm no passo 2, pela migração.
# O que acontece: o RDS cria uma instância PostgreSQL 16 só do piloto, separada do contato-venda (o banco da
# captação), na mesma rede padrão, na mesma zona (us-east-1d) e no mesmo grupo de sub-redes. A senha do dono é
# sorteada pelo Terraform (random_password) e fica no estado do carga_mapa. A URL do dono do contato-venda mora em outro
# lugar (variável de ambiente da função da migração e SSM), não no estado. Assim a publicação não precisa criar nem ler
# segredo no Secrets Manager.
# Saída: a instância compras-piloto, sem acesso público, dentro do grupo de segurança contato-venda-db, que já aceita
# na porta 5432 o grupo contato-venda-banco-lambda. Por isso nenhuma regra de rede muda aqui, o mesmo padrão da função
# da migração (migracao.tf).
#
# Como as funções do piloto chegam ao banco (passo 2): cada uma nasce com o nome carga-mapa-compras-*, na sub-rede de
# var.zona_do_banco, com o grupo data.aws_security_group.lambda_banco, e recebe a URL do banco na variável de ambiente
# CONTATO_COMPRAS_BANCO_URL, montada no passo 2 a partir do random_password daqui. A função na rede privada não alcança o Secrets
# Manager nem o SSM (não há saída para a internet nem ponto de acesso pago), e por isso a URL vai na variável, como no
# contato-venda.
#
# O efeito de usar o grupo de segurança que já existe: a rede deixa os mesmos clientes do contato-venda abrirem conexão
# com os dois bancos, e o que separa um banco do outro é a senha de cada um. O grupo em si não muda.
#
# Custo: US$ 13,98 por mês (db.t4g.micro a US$ 0,016 por hora, mais 20 GB de gp3 a US$ 0,115 por GB). A cópia de
# segurança de 7 dias cabe na franquia do tamanho do disco.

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

# Sem caractere especial: a senha entra numa URL de conexão, e letra e número dispensam escape.
resource "random_password" "dono_compras_piloto" {
  length  = 32
  special = false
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
  password = random_password.dono_compras_piloto.result
  port     = 5432

  multi_az               = false
  publicly_accessible    = false
  availability_zone      = var.zona_do_banco
  db_subnet_group_name   = "default"
  vpc_security_group_ids = [data.aws_security_group.banco.id]

  backup_retention_period = 7
  deletion_protection     = true
  skip_final_snapshot     = false
  # O nome do último retrato nasce junto da exclusão, que a proteção acima e o teto da publicação já barram.
  final_snapshot_identifier = "${var.banco_compras_piloto}-final"
  copy_tags_to_snapshot     = true

  auto_minor_version_upgrade   = true
  performance_insights_enabled = false
  monitoring_interval          = 0

  tags = {
    instancia = "compras-piloto"
  }
}
