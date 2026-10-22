# Mudanças

Uma linha por mudança, a tag mais nova em cima (engenharia, seção 3.12).

## v0.0.1, 22/10/2026

Esqueleto de engenharia: pacote `contato` com configuração por instância, banco SQLite em WAL com
migração numerada (`0001_init.sql`, 35 tabelas do desenho mais `schema_version` e `meta`), chave de
envio única, testes, CI com grep de segredo, lint e cobertura mínima de 60%, `deploy.sh` e runbook
em esqueleto. Nenhum job envia nada.
