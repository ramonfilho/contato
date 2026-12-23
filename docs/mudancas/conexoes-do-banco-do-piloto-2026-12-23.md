## Sem tag, 23/12/2026 (branch conexoes-do-banco-do-piloto-2026-12-23)

- Com o teto de conexões do `compras_app` cheio, a função do banco do piloto espera e tenta sozinha por até 6 s, em vez de devolver "too many
  connections for role" (`contato/conexao_da_funcao.py`). Vale para a tela, o leitor dos documentos e a cópia noturna, que chamam a mesma função.
- Depois de cada operação ela conta as conexões do usuário e, com mais de 4 abertas, fecha a sua. Antes, cada cópia parada segurava a dela.
- A conexão parada há mais de 4 minutos é trocada antes do uso, e o papel ganha `idle_session_timeout` de 5 minutos, aplicado pela operação `migrar`.
- O teto continua em 10. A conta está em `contato/lambdas/compras_migracao.py`: a máquina tem 1 GB, e um teto maior não atende mais gente ao mesmo tempo.
- Nenhuma migração, tabela, permissão ou recurso novo.
- Testes: `tests/test_conexao_da_funcao.py` e `tests/test_compras_piloto.py`.
