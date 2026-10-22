# Mudanças

Uma linha por mudança, a tag mais nova em cima (engenharia, seção 3.12).

## v0.1.0, 22/10/2026

- A guarda de instância sai do `db.py` para `contato/guarda.py`, com linha de comando (roadmap 1.4).
- Entram o molde de job `contato/jobs/base.py` (guarda, PAUSADO, `runs`, `heartbeat`), a rodada vazia
  `contato/jobs/vazio.py`, `contato/heartbeat.py` e o portão `contato/limite.py`, que consulta
  `python3 ~/.claude/limite/limite.py status` antes de qualquer chamada de modelo (1.4).
- O prefixo do launchd vira `com.bringdata.<instancia>` nos dois TOMLs (1.4).
- A migração roda declaração por declaração dentro do `BEGIN IMMEDIATE` e relê a versão sob a trava, e
  o WAL tenta de novo quando colide: dois processos abrindo o banco novo juntos aplicam cada migração
  uma vez só. Entra `scripts/rodada.sh` (trava por pasta, limite de tempo, log) (1.5).
- `contato/segredos.py` lê o ambiente e o Keychain, com `conferir` que nunca imprime o valor (1.6).
- `requirements.txt` sai do `pip freeze` do dia, tudo com `==` (Python 3.11.6 do pyenv), e o
  `scripts/deploy.sh <tag> [venda|partido]` instala a tag: recusa clone com mudança não commitada, nome
  que não é tag e tag cujo `__version__` diz outra versão, e depois faz checkout, pip install,
  migrações e recarrega os plists de `launchd/` (1.7).
- `launchd/com.bringdata.venda-batimento.plist`: a rodada vazia da venda às 06:50, todo dia. O plist
  chama o lançador do empregabilidade, porque o `/bin/bash` direto leva `Operation not permitted` na
  Mesa (código 126, visto na primeira carga), e o `scripts/rodada.sh` lê o job e a instância de
  `CONTATO_JOB` e `CONTATO_INSTANCIA` quando os argumentos faltam e recusa nome de job com caminho (1.8).
- `contato/migrations/0002_contato.sql`: `pessoa.uf` obrigatório com duas letras, os índices dos jobs e as
  chaves únicas de `canal_pessoa` e `porta`, que deixam a captura rodar de novo sem duplicar (2.5).

## v0.0.1, 22/10/2026

Esqueleto de engenharia: pacote `contato` com configuração por instância, banco SQLite em WAL com
migração numerada (`0001_init.sql`, 35 tabelas do desenho mais `schema_version` e `meta`), chave de
envio única, testes, CI com grep de segredo, lint e cobertura mínima de 60%, `deploy.sh` e runbook
em esqueleto. Nenhum job envia nada.
