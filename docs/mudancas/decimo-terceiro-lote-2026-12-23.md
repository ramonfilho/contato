## Sem tag, 24/12/2026 (branch decimo-terceiro-lote-2026-12-23)

- O pedaço de texto em volta de cada número em dúvida (#364) passa pela regra do CPF (#357) nas duas saídas, a busca da tela e a base do redator, antes
  do corte. As duas mudanças nasceram ao mesmo tempo, e só juntar os ramos mostraria o CPF. O conserto está no próprio #364.
- Teste a mais em `tests/test_cpf_no_texto.py`: o CPF nas 13 formas, partido pelo corte. Ele falha com a junção simples.
