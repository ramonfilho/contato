## Sem tag, 31/12/2026 (branch item-nas-tres-2)

**O Novo pedido mostra sempre três opções.** A mais provável já vem marcada, e quem concorda com ela não dá clique nenhum. Antes a linha mostrava um item só quando o modelo tinha certeza de 70 ou mais, e o
item certo ficava em segundo ou terceiro sem aparecer. Vale também para a sugestão da busca, que é o que fica na linha quando o modelo não responde.

**As três são as que o modelo escolheu, e a regra só troca a ordem entre elas** (`contato/contraria_o_pedido.py`). A opção que contraria o que a pessoa escreveu perde a frente: arroz integral para "arroz branco",
ventilador de 3 pás para "6 pás".
- De fora das três só entra item com o mesmo nome de Catálogo, quando as três contrariam o pedido, e só se ele mostra tudo o que a outra mostra do pedido. A primeira do modelo nunca sai das três.
- A medida só tira a frente de um item quando outro do mesmo nome diz a medida pedida e mostra o mesmo do pedido. O lençol de 100 cm serve à maca de 90 cm quando não há o de 90. Item que não diz medida não
  passa na frente de um que diz. Quem acerta uma medida do pedido também não sai para outro que cala essa medida: a solda de prata de 45% fica, mesmo com outro diâmetro.
- O Catálogo escreve a porcentagem como "45 PER", e a regra lê essa forma como 45%. "Com ou sem cremalheira" serve dos dois jeitos, e não tira item nenhum.
- Sem o modelo, as três são as primeiras coisas diferentes da conta do banco, como já era, e a mesma regra arruma a ordem.

**No celular, cada opção ocupa até três linhas.** O resto do texto abre no botão Ver tudo, que não muda a escolha. O campo da lista, que repete a opção marcada, também fica em três linhas.

**A pergunta da medida** ("Qual a voltagem?") só toma o lugar das três quando mostra três medidas ou mais, com as três opções dentro dela. Cada resposta leva a um item que diz o mesmo que o
pedido em tudo o que a pessoa escreveu e o Catálogo diz. Em "tijolo cerâmico 8 furos", o botão "9 cm" levava a um tijolo de 6 furos, e essa resposta sai. Quando sobram menos de três, ficam as três opções com
o texto inteiro. Em 335 pedidos com o modelo, a pergunta apareceu em 4.

**A medida, no Mac, com a base das compras do país e sem juiz de modelo.** A conta é de programa, com a mesma resposta guardada do modelo para as duas versões. Certo na tela, antes e depois:

| Pedidos | Com o modelo | Sem o modelo |
| --- | --- | --- |
| Metade aberta do gabarito, 60 compras | 52 e 54 | 38 e 41 |
| 10 casos de Contagem | 8 e 10 | 5 e 8 |
| 3 pedidos que falharam no ar | 3 e 3 | 1 e 2 |
| 32 pedidos da conferência de 31/12/2026 | 31 e 32 | 24 e 29 |
| 200 pedidos de provas antigas, com o código que o órgão comprou | 145 e 164 | 126 e 131 |

- Em nenhum dos 305 a versão nova tira um certo que a de antes mostrava, com o modelo e sem ele. A regra foi escrita olhando os 105 primeiros. Nos 200, a parte com o modelo não mudou depois de medida. A parte
  sem o modelo mudou uma vez, porque a primeira forma tirava o certo em 6.
- Fora dos 305 foram mais 1.071 telas com o modelo, e parte delas repete o pedido com outra resposta. Em 758 delas o certo está escrito, e nenhum saiu. A primeira escolha do modelo também não saiu em nenhuma.
  Entre elas estão 230 textos reais de compras do país, escolhidos em parte para provocar o erro (91 antes e 115 agora), e 180 sorteados (43 e 52).
- Sem o modelo, em 2.200 textos reais de compras do país, o certo ficou na tela em 1.741 antes e em 1.782 agora, e 7 perderam o item comprado. Em nenhum dos 7 o comprado é o que o texto pede. Três são do
  mesmo material com outra medida: o texto pede 2 ml, 125 ml e 12 mm, e o comprado tem 100 ml, 250 ml e 24 mm. Quatro são materiais comprados com código de serviço, como o poste de concreto comprado como
  manutenção de software.
- Em outros 40 pedidos comuns, escritos por quem conferiu, o certo ficou na tela em 38 antes e em 39 agora, com o modelo e sem ele.
- A outra metade do gabarito, de 60 compras, está fechada e não foi aberta. O número dela não foi medido.
- Nenhuma pergunta nova ao modelo: o custo por pedido continua o mesmo. A regra leva 5 milissegundos no meio e 16 no pior, em 399 pedidos.

**Para publicar:** não há migração. A resposta guardada antes desta regra deixa de valer, e cada texto é perguntado uma vez de novo. `PEDIDO_TRES_OPCOES=nao` continua desligando as opções.
