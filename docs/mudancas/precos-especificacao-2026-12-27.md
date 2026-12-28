## Sem tag, 27/12/2026 (branch precos-especificacao-2026-12-27)

- O preço de um item compara coisa igual com coisa igual. De cada compra o modelo escreve o que contraria o item, o que falta e quanto vem em cada unidade, e quem decide é o programa
  (`contato/juiz_dos_precos.py`), com a trava das unidades de medida (`contato/trava_das_unidades.py`). As compras aceitas são lidas uma segunda vez, em todo item, e só as que passam de novo dão o valor.
- Quando os preços achados são de medidas diferentes, o item mostra "Escolha a medida" com a mais comprada já escolhida e já no valor. Nada segura o envio. Há um botão só para o preço diferente de
  verdade, de 1,4 vez para cima, e os tipos de preço parecido viram um. A medida que entrou, e quem escolheu, saem na planilha e na tabela do processo (migração 0077, a ação `escolheu`).
- O valor incerto sai escrito ao lado do preço e dentro do item, com o menor e o maior preço, ou com a medida do pedido que as compras não dizem.
- "12.000 BTUs" e o "12 000 BTUS" do Tribunal são a mesma medida, e a resma não vale mais uma caixa. Os dois erros tiravam compra igual da conta, ou punham outra embalagem nela.
- A resposta sobre os tipos também fica guardada, com o texto do item e das compras no nome dela, e a mesma pergunta não se paga duas vezes.
- Nenhum valor absurdo vira preço (`contato/bom_senso_dos_precos.py`), e quem decide é a conta, sem o modelo. O preço do saco de 20 quilos escrito como preço do quilo, o da caixa dividida por 100 e o do
  contrato inteiro escrito como preço de uma unidade só entram na leitura que combina com o que os outros órgãos pagaram. O valor a mais de 8 vezes do que os outros pagaram, ou de 10 vezes do que a
  prefeitura já pagou, e o que sai de compras que não concordam entre si, deixam o item "A cotar", com o motivo em uma frase. A compra de um aparelho também não dá mais o preço do aluguel dele.
