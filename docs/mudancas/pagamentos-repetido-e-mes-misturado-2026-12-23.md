## Sem tag, 23/12/2026 (branch pagamentos-repetido-e-mes-misturado-2026-12-23)

- Na prova de 23/12/2026, 2 de 36 leituras de mês dos pagamentos da prefeitura gravaram valor a mais sem alarme. Outubro de 2026 ganhou
  R$ 2.860.733,75 por 5 pagamentos repetidos, e abril de 2026 ganhou R$ 15.385,14 por 5 linhas de dezembro de 2025 sem data de liberação.
- `contato/pagamentos_do_municipio.py`: o pagamento repetido (mesmo credor, número de NAP, ano e valor) conta uma vez só. O mesmo pagamento
  com dois valores recusa o mês.
- O mês cujo arquivo traz linha de outro mês, ou não fecha com o "Mostrando 1 até 10 de N resultados" da mesma pesquisa, é pedido de novo
  até 3 vezes. Se continuar assim, ele não é gravado, o banco fica com a leitura anterior e o motivo vai em `pendentes`. Antes, a linha
  liberada em outro mês saía da soma e o mês era gravado sem aviso. O portal mostra só a quantidade, e não a soma em reais.
- `contato/lambdas/compras_leitor.py`: o mês misturado ou com linha recusada levanta erro também na leitura do passado (`desde`), e o alarme
  `carga-mapa-compras-leitor-com-erro`, que já existe, avisa.
- Decisão 170 do Ramon, 23/12/2026 ("170 sim"): a linha sem data de liberação com a NAP de mais de um mês antes do mês pedido fica fora da
  soma, e o número dela sai no alarme. O resto do mês é gravado. A regra desliga em `RECUSAR_SEM_LIBERACAO_ANTIGA`.
- Sem migração, sem banco ou tabela nova e sem mudança na nuvem. Testes em `tests/test_pagamentos_do_municipio.py`.
