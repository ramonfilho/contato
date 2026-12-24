## Sem tag, 24/12/2026 (branch prova-isolamento-pelo-plano-2026-12-24)

- Operação nova `prova.isolamento_pelo_plano` da função do banco do piloto (item 0.4, login por secretaria). Ela liga uma compra inventada a
  uma linha do plano anual de uma secretaria e confere que só essa secretaria e o setor central acham a compra. A transação termina
  sempre desfeita.
- Nenhuma compra real passa a ser ligada ao plano, porque essa ligação saiu do sistema de Contagem em 18/12/2026.
- Sem migração. `busca_do_piloto.buscar` e `compras_contratos.compras_por_secretaria` ganham o parâmetro `visao`, com o valor de antes por padrão.
- Conserto: em `compras_do_orgao.por_secretaria`, o campo `pelo_plano` dava sempre zero com o usuário restrito do ar, porque a consulta juntava a
  tabela `secretaria`, que a regra de acesso por linha esconde dele. Agora usa o cadastro que o usuário enxerga.
- Testes: `tests/test_isolamento_pelo_plano.py`.
