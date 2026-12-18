## Sem tag, 2026-12-18 (branch banco-compras-piloto-2026-12-18)

- Banco novo e vazio do piloto de compras de Contagem: a instância RDS `compras-piloto` (PostgreSQL 16.15, db.t4g.micro, 20 GB gp3, uma zona, sem acesso público, senha mestra gerida pelo RDS), separada do `contato-venda`. O grupo de segurança dela nasce sem regra de entrada. Arquivo: `carga_mapa/terraform/banco_compras_piloto.tf`.
- O papel de publicação e o teto dele ganham só as ações de RDS, grupo de segurança, Secrets Manager e KMS que esse banco exige (`infra/github`). O administrador aplica essa pasta antes do merge.
