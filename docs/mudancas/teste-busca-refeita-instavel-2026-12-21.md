## Sem tag, 21/12/2026 (branch teste/busca-refeita-instavel-2026-12-21)

- Os testes de `tests/test_busca_dos_termos_refeita.py` deixam de depender do que as outras conexões do servidor
  Postgres estão fazendo. Dois deles conferiam o total de publicações refeitas pelo caminho curto (`publicacoes`), e
  esse total soma a varredura com o fecho. O fecho refaz toda publicação escrita depois da transação aberta mais antiga
  do servidor inteiro (`marca._INSTANTE`). Com uma transação de escrita aberta em outra conexão, de qualquer banco,
  desde antes de o teste gravar as publicações, o fecho refazia as que a varredura já tinha refeito, e o total saía 10
  em vez de 5 (e 6 em vez de 3 no teste da função da migração). Medido em 21/12/2026, antes do conserto: 3 falhas em 3
  rodadas com uma transação parada em outro banco do servidor e 3 falhas em 3 rodadas com `pytest -n 8`, contra 3
  rodadas verdes com o servidor quieto. Agora os testes conferem as publicações da varredura (`publicacoes` menos
  `tardias`), que só dependem da tabela do teste, e um teste novo abre a transação vizinha de propósito e confere a soma
  (5 da varredura, 5 do fecho, 10 no total, e o mesmo achado gravado). O código de `contato/marca.py` não mudou: refazer
  a mais é a escolha segura dele, e o que fica gravado é igual.
