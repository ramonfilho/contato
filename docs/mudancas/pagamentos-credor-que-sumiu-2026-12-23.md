## Sem tag, 23/12/2026 (branch pagamentos-credor-que-sumiu-2026-12-23)

- Decisão 148 do Ramon (23/12/2026, "148: SIM"): o credor que não vem mais do portal da prefeitura no mês relido fica com 0 pagamento e
  valor 0 naquele mês, sem a linha ser apagada. A leitura de 18/12/2026 deixou 7 linhas assim no banco, em 2025-03, 2025-08 e 2026-12.
- `contato/pagamentos_do_municipio.py`: `gravar` zera a linha e escreve na coluna `naps` o dia em que foi zerada e o que havia antes. Reler não
  troca essa data, e o credor que volta ao portal recupera os números. A resposta de cada mês ganha a contagem `zerados`.
- Mês que falhou na leitura, mês sem nenhuma linha e mês que só trouxe linha de outro mês não zeram ninguém.
- `ligar` deixa o mês zerado fora do período e das NAPs do credor, e o credor zerado em todos os meses não prova órgão.
- Sem migração e sem mudança na nuvem. Depende do pacote 294. Testes em `tests/test_pagamentos_zerados.py`.
