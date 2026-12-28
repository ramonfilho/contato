## Sem tag, 28/12/2026 (branch precos-defeitos-2026-12-28)

- Duas empresas de nome parecido só contam como uma quando o CNPJ é da mesma empresa (`mesma_empresa`, em `contato/pesquisa_de_precos.py`). Sem o CNPJ de uma delas, vale o nome, como antes.
  A mesma função vale na lista das consultadas, em quem já vendeu e na tabela do processo. Duas consultadas com o nome igual aparecem com o CNPJ na escolha de quem respondeu.
- A anotação da resposta ganhou o CNPJ, opcional, com os dois últimos números conferidos (coluna `cnpj` em `acao_na_pesquisa_de_precos`).
- A metade do preço vai sempre para cima, em Decimal, na conta, na tela e na planilha. R$ 1,13 e R$ 1,14 dão R$ 1,14.
- O preço que sai da conta não sai mais com a frase de que passa de um valor igual a ele.
