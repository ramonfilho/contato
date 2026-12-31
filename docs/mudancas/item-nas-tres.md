## Sem tag, 31/12/2026 (branch item-nas-tres)

**O Novo pedido mostra sempre três opções.** A mais provável já vem marcada, e quem concorda com ela não dá clique nenhum. Antes a linha mostrava um item só quando o modelo tinha certeza de 70 ou mais, e o
item certo ficava em segundo ou terceiro sem aparecer. Vale também para a sugestão da busca, que é o que fica na linha quando o modelo não responde.

**O item que contraria o que a pessoa escreveu sai das três** (`contato/contraria_o_pedido.py`). A regra compara o que os dois lados dizem da mesma coisa: serviço ou material, medida em qualquer unidade, mínimo e
máximo, voltagem, quantidade de partes, código (CA-50 e CA-60), tamanho, material, cor, "com" e "sem", e palavras que se excluem (arroz branco e integral). O que só um lado diz não é contradição. O item não some:
ele desce na lista, e só volta às três quando não há outro para o lugar. A conta do banco, usada quando o modelo passa do prazo, obedece à mesma regra. O mesmo produto com dois códigos não gasta duas opções.

**A pergunta da medida** ("Qual a voltagem?") só toma o lugar das três quando mostra três medidas ou mais, com as três opções dentro dela.

**A medida, no Mac, com a base das compras do país e sem juiz de modelo.** A conta é de programa, contra um gabarito com os códigos certos de cada pedido.
- Metade aberta, 60 compras: o certo aparece na tela em 54, e antes em 52. Com o modelo fora do ar, em 46, e antes em 38.
- Metade fechada, 60 compras, rodada uma vez só no fim, com respostas novas do modelo: o certo aparece na tela em 49, e antes em 48. Nas três primeiras da lista era 50 e ficou 49, então uma compra saiu das três.
  A causa não foi procurada, para a metade continuar fechada: pode ser a regra nova ou a resposta nova do modelo.
- As duas metades juntas: 103 de 120 na tela, e antes 100. A régua pede o certo nas três em todas, e ela não foi alcançada.
- 10 casos de Contagem: 10 de 10, e antes 8.
- Nos 73 pedidos abertos, a tela tinha entre as três primeiras um item que a regra acusa em 18. Agora tem em 1, porque ali não há outro.
- A regra não acusou nenhum dos 129 códigos certos do gabarito aberto. Ela foi escrita olhando estes pedidos.
- Nenhuma pergunta nova ao modelo: o custo por pedido continua o mesmo, e a regra leva 6 milissegundos no meio e 14 no pior.

**O que não resolve.** Faltam 17 das 120. Em 5 dos 6 pedidos abertos que sobram, o código certo não chega aos 20 itens que o modelo lê, ou não é conhecido. É conserto da busca, e não da ordem.

**Para publicar:** não há migração. A resposta guardada antes desta regra deixa de valer, e cada texto é perguntado uma vez de novo. `PEDIDO_TRES_OPCOES=nao` continua desligando as opções.
