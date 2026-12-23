## Sem tag, 23/12/2026 (branch pagamentos-linha-de-outro-mes-2026-12-23)

- O arquivo de um mês do portal Contas Públicas às vezes traz linhas de outro mês. Na leitura de 18/12/2026, o de agosto de 2025 trouxe a
  parcela da Câmara de agosto de 2026 (NAP 27468, R$ 8.448.679,37), e o banco ficou com 27 pagamentos onde o portal tem 26. Em 23/12/2026,
  novembro de 2026 veio com 4.299 linhas às 08:11 e com 3.846 às 08:12, e pelo menos 294 das linhas a mais tinham NAP de junho.
  A data da liberação dessas linhas não foi vista, porque a resposta diferente não se repetiu.
- `contato/pagamentos_do_municipio.py`: `so_do_mes` tira, antes da soma, a linha com liberação em outro mês. A linha sem liberação fica, a não
  ser que a NAP seja de um mês depois do pedido. A resposta de cada mês diz quantas saíram (`de_outro_mes`).
- Sem migração e sem mudança na nuvem. Teste com o caso real em `tests/test_pagamentos_do_municipio.py`.
