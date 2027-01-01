## Sem tag, 31/12/2026 (branch item-nome-e-texto)

**O que muda um item do outro chega ao modelo.** A pergunta tem tamanho fixo, e a descrição comprida perdia o fim. Na "seringa descartável 5 ml com agulha 25x7", dez dos vinte itens chegavam com o texto
igual, porque a agulha vinha depois do corte, e o certo ficava fora das três opções. Agora, quando o corte pega algum item de um nome, o que é só de um item vem logo depois do nome, e o que mais da metade
dos itens do mesmo nome também diz vai para o fim (`_o_que_muda_antes`, em `contato/escolha_do_item.py`). O texto que cabe inteiro fica na ordem do Catálogo, e a tela não muda.

| Pedidos | Certo entre as três, antes | Depois |
| --- | --- | --- |
| Metade aberta do gabarito, 60 compras | 54 | 54 |
| 10 casos de Contagem | 10 | 10 |
| 3 pedidos que falharam no ar | 3 | 3 |
| 32 pedidos da primeira conferência | 32 | 32 |
| 40 pedidos da segunda conferência | 39 | 40 |
| 60 pedidos com nome popular | 49 | 49 |

Foram 3 rodadas de cada versão, no Mac, com a base das compras do país, e as três deram o mesmo número. Nenhum pedido perdeu o certo. A pergunta foi de 2.385 para 2.386 pedaços de palavra na média.

**A escolha guardada é refeita quando a regra muda.** A chave da resposta guardada agora leva também a instrução e o modelo que respondem na hora (`contato/item_ja_escolhido.py`). O "arroz branco tipo 1
pacote de 5 kg", que abria com o arroz integral guardado antes, é perguntado de novo na primeira vez que alguém o escreve.
