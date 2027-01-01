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

**Quem usa outro nome acha o item.** O Catálogo escreve BUGANVÍLIA e COLONOSCÓPIO, e a pessoa escreve "três marias" e "videocolonoscópio". A lista de nomes que já existia tem de 3 a 8 nomes por família, e numa
família larga não cabe o nome de cada coisa. Agora há uma segunda lista, `contato/dados/nomes_das_variedades.txt`, com os outros nomes de cada variedade de material que 3 órgãos do país ou mais compraram.
- Ela foi feita antes, no Mac, por `scripts/nomes_das_variedades.py`, com 989 perguntas ao modelo médio pela assinatura. A regra de quem entra é de conta, e a pergunta não cita pedido nenhum. Ficaram 36.185
  variedades e 108.918 nomes. O nome que serve a mais de 5 variedades fica fora.
- Na hora do pedido, o item que tem um nome inteiro no texto entra entre os vinte que o modelo lê, em até 4 lugares do fim (`itens_pelo_nome` e `_com_os_do_nome`, em `contato/compras_por_item.py`). O pedaço
  de nome não conta, nem o nome que um finalista da mesma família já diz. A conta das compras não muda.
- A chegada diária das compras por item leva a lista ao banco, em 8 partes de umas 7.600 linhas, e faz perguntar de novo o item guardado antes dela (`contato/jobs/chegada_das_compras_por_item.py`). Sem a
  lista no banco, a busca funciona como antes.

| Pedidos | Certo entre as três, só com o texto novo | Com os nomes |
| --- | --- | --- |
| Metade aberta do gabarito, 60 compras | 54 | 56 |
| 10 casos de Contagem | 10 | 10 |
| 3 pedidos que falharam no ar | 3 | 3 |
| 32 pedidos da primeira conferência | 32 | 32 |
| 40 pedidos da segunda conferência | 40 | 40 |
| 60 pedidos com nome popular | 49 | 53 |
| 28 pedidos com nome popular, escritos depois da lista e antes de olhar para ela | 24 | 25 |

As seis primeiras linhas têm 3 rodadas, com o mesmo número nas três, e nenhum pedido perdeu o certo. A regra do que entra entre os vinte foi ajustada olhando esses pedidos, e a última linha é a que ficou de
fora do ajuste. Em outros 200 pedidos de provas antigas, com uma rodada, o certo foi de 164 para 165 com as duas mudanças: dois pedidos ganharam, e uma cama hospitalar perdeu, por causa da ordem do texto.
A pergunta ao modelo foi de 2.385 para 2.412 pedaços de palavra na média, o que soma 0,01 centavo de dólar por pedido.
A consulta dos nomes leva 4 milissegundos no meio e 250 no pior, em 138 medidas com o Mac ocupado, e a conta inteira do banco ficou no mesmo tempo de antes.

**A escolha guardada é refeita quando a regra muda.** A chave da resposta guardada agora leva também a instrução e o modelo que respondem na hora (`contato/item_ja_escolhido.py`). O "arroz branco tipo 1
pacote de 5 kg", que abria com o arroz integral guardado antes, é perguntado de novo na primeira vez que alguém o escreve.
