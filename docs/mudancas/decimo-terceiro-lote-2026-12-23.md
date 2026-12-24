## Sem tag, 23/12/2026 (branch decimo-terceiro-lote-2026-12-23)

- Na busca da tela, o pedaço de texto em volta de cada número em dúvida (#364) passa pela regra do CPF (#357): o CPF vira bolinhas no pedaço, antes do
  corte, e some das duas leituras do número. As duas mudanças nasceram ao mesmo tempo, e só juntar os ramos mostraria o CPF nesse pedaço.
- A base de leitura do redator fica como o #364 a escreveu, porque o texto que o redator recebe não muda com a regra do CPF.
- Teste: `tests/test_cpf_no_texto.py`, com o CPF nas 13 formas e partido pelo corte. Ele falha com a junção simples.
