## Sem tag, 28/12/2026 (branch precos-defeitos-2026-12-28)

- Duas empresas de nome parecido só contam como uma quando o CNPJ é da mesma empresa (`mesma_empresa`, em `contato/pesquisa_de_precos.py`). Sem o CNPJ de uma delas, vale o nome, como antes.
  A mesma função vale na lista das consultadas, em quem já vendeu e na tabela do processo. Duas consultadas com o nome igual aparecem com o CNPJ na escolha de quem respondeu.
- A anotação da resposta ganhou o CNPJ, opcional, com os dois últimos números conferidos (coluna `cnpj` em `acao_na_pesquisa_de_precos`).
- A metade do preço vai sempre para cima, em Decimal, na conta, na tela e na planilha. R$ 1,13 e R$ 1,14 dão R$ 1,14.
- O preço que sai da conta não sai mais com a frase de que passa de um valor igual a ele.
- O programa não escolhe mais sozinho entre o rolo e o metro, nem entre a caixa e a unidade, quando as compras dos outros órgãos servem às duas e a prefeitura nunca comprou. A página mostra as duas, com o
  preço de cada uma e a mais provável marcada, e o item só ganha valor com o clique (`reler`, em `contato/bom_senso_dos_precos.py`). O envio da etapa diz qual item espera a medida.
- A compra que já passou da etapa dos preços guarda o valor com que passou: o envio grava a conta usada (`conta_dos_precos`, em `andamento_da_compra`), e a compra enviada antes disso segue
  com a conta de antes. Quem mudar a conta do valor soma um em `pesquisa_de_precos.CONTA`.
- O preparo faz dez itens ao mesmo tempo, com no máximo 4 ligações ao banco por compra.
- O total pela metade, ou de R$ 0,00, diz quantos itens estão sem preço, na página e na tabela do processo.
  O preço escrito em cada resposta também fica como estava: R$ 2,665 continua R$ 2,66 na lista dela.
- A lista das consultadas confere os dois últimos números do CNPJ, como a resposta da empresa.
- O número da migração da escolha da medida mudou, e está só no nome do arquivo.
- O link do PDF aceita qualquer endereço (`_endereco`, em `contato/escrita_em_pdf.py`): a letra especial vai codificada, a pontuação da frase fica de fora, e o pedaço partido em outra linha leva
  ao endereço inteiro dele, sem colar a palavra seguinte.
- A compra cujo texto fala da própria comparação (dela como linha, das outras da lista ou do item que se procura) sai da conta antes de ir ao modelo (`fala_com_quem_le`, em `contato/juiz_dos_precos.py`).
