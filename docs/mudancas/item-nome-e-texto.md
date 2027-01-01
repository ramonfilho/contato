## Sem tag, 01/01/2027 (branch item-nome-e-texto)

**O que muda um item do outro chega ao modelo.** A pergunta tem tamanho fixo, e a descrição comprida perdia o fim. Na "seringa descartável 5 ml com agulha 25x7", dez dos vinte itens chegavam com o texto
igual, porque a agulha vinha depois do corte, e o certo ficava fora das três opções. Agora, na descrição que não cabe, vai para o fim o que mais itens do mesmo nome também dizem, uma parte por vez e só até o
resto caber (`_o_que_muda_antes`, em `contato/escolha_do_item.py`). O resto fica na ordem do Catálogo, e a tela não muda.

**Quem usa outro nome acha o item.** O Catálogo escreve BUGANVÍLIA e COLONOSCÓPIO, e a pessoa escreve "três marias" e "videocolonoscópio". A lista de nomes que já existia tem de 3 a 8 nomes por família, e numa
família larga não cabe o nome de cada coisa. Agora há uma segunda lista, `contato/dados/nomes_das_variedades.txt`, com os outros nomes de cada variedade de material que 3 órgãos do país ou mais compraram.
- Ela foi feita antes, no Mac, por `scripts/nomes_das_variedades.py`, com 989 perguntas ao modelo médio pela assinatura. A regra de quem entra é de conta, e a pergunta não cita pedido nenhum. Ficaram 36.185
  variedades e 108.918 nomes. O nome que serve a mais de 5 variedades fica fora.
- Na hora do pedido, o modelo lê os vinte da busca e, depois deles, até 2 itens que têm um nome inteiro no texto (`itens_pelo_nome` e `_com_os_do_nome`, em `contato/compras_por_item.py`). Eles vêm a mais e
  não tiram nenhum dos vinte. Na primeira versão eles tomavam até 4 dos vinte lugares, e "manga comprida protetor solar uv" perdia a camisa para uma muda de mangueira. O pedaço de nome não conta, nem o nome
  que um finalista da mesma família já diz. A conta das compras não muda.
- A chegada diária das compras por item leva a lista ao banco, em 8 partes de umas 7.600 linhas, e faz perguntar de novo o item guardado antes dela (`contato/jobs/chegada_das_compras_por_item.py`). Sem a
  lista no banco, a busca funciona como antes.

Certo entre as três opções, no Mac, com a base das compras do país. A coluna "Antes" é o PR 515 no commit 649e5f24:

| Pedidos | Antes | Com as duas mudanças |
| --- | --- | --- |
| Metade aberta do gabarito, 60 compras | 54 | 56 |
| 10 casos de Contagem | 10 | 10 |
| 3 pedidos que falharam no ar | 3 | 3 |
| 32 pedidos da primeira conferência | 32 | 32 |
| 40 pedidos da segunda conferência | 39 | 40 |
| 60 pedidos com nome popular | 49 | 53 |
| 30 pedidos com nome popular da terceira conferência | 25 | 28 |
| 20 pedidos comuns da terceira conferência | 19 | 19 |

Foram 3 rodadas de cada versão, com o mesmo número nas três, e nenhum desses 255 pedidos perdeu o certo. Em uma rodada, 200 pedidos de provas antigas foram de 164 para 166, 100 pedidos das conferências do
PR 515 ficaram em 99, e 410 textos reais de compras do país foram de 170 para 171. Dois textos reais confusos saíram nessa rodada, e os dois aparecem ou somem conforme a rodada.

**Uma cama hospitalar perde o certo, e isso fica aberto.** O pedido é "cama hospitalar fowler elétrica, com sistema de acesso rápido ao paciente (SARP)", e o certo é a 631469. Antes, o texto era cortado antes da
posição da cama, as camas chegavam iguais, e o modelo desempatava por quantos órgãos compraram. Agora ele lê a posição e prefere as que dizem só "fowler", porque o Catálogo chama o acesso rápido de "CPR". Dezesseis
ordens do texto foram ensaiadas. Só uma manteve a cama, a que volta a esconder a posição, e ela tira o certo da seringa de 5 ml com agulha. A 631469 só difere da 631467 pela bateria, que o pedido não cita.

A pergunta ao modelo foi de 1.765 para 1.840 pedaços de palavra na média, e cada pedido custa 0,76 centavo de dólar na média e 0,98 no pior, em 263 pedidos, sem a sobra do programa do Mac. A consulta dos nomes leva
4 milissegundos no meio e 23 no pior, em 90 pedidos.

**A escolha guardada é refeita quando a regra muda.** A chave da resposta guardada agora leva também a instrução e o modelo que respondem na hora (`contato/item_ja_escolhido.py`). O "arroz branco tipo 1
pacote de 5 kg", que abria com o arroz integral guardado antes, é perguntado de novo na primeira vez que alguém o escreve.
