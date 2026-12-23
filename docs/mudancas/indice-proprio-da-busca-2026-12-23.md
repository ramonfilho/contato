## Sem tag, 23/12/2026 (branch indice-proprio-da-busca-2026-12-23)

- Reserva: a busca de compras parecidas em outros órgãos (`contato/compra_parecida_na_captacao.py`) pode ler de um índice próprio, guardado em
  tabelas do mesmo banco de 1 GB (`contato/indice_da_busca.py`, migração 0033, número provisório). Hoje ela é cancelada no teto de 8 s.
- A migração só cria tabelas vazias e os gatilhos que anotam a publicação que mudou. Sem o índice montado, vale o caminho da migração 0029.
- O job `contato/jobs/indice_da_busca.py` entra na carga diária. Ele junta as novidades do dia, e monta a base inteira na primeira vez ou quando
  mais de 150 mil publicações mudam de uma vez, com freio de 4 MB por segundo e teto de 50 minutos.
- O que muda para quem usa: a publicação nova passa a entrar na busca uma vez por dia. A cancelada some na hora.
- O usuário restrito do banco ganha apagar e esvaziar só nas tabelas do índice (`carga_mapa/permissoes.py`).
- Testes em `tests/test_indice_da_busca.py`: a lista do índice é igual à do caminho antigo depois da montagem e das novidades.
