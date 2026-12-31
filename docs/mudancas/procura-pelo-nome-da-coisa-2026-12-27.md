## Sem tag, 27/12/2026 (branch procura-do-pedido-2026-12-27)

A compra parecida entra pelo nome da coisa, e a lista sai em duas partes. Não muda o banco.

1. Só entra na lista a compra de Contagem que tem um nome da coisa no título ou nos itens (`contato/nomes_da_coisa.py`). O sentido só ordena quem entrou.
2. A lista sai primeiro com as compras que têm o que a pessoa digitou. Quando elas são menos de 3 e o modelo ainda não disse os outros nomes, a página pede o resto (`acao=completar`), e as novas entram no fim. O que está na tela não muda de lugar, e o aviso e a busca em outros órgãos entram abaixo.
3. Aos 2,6 segundos a lista sai com o que o modelo já respondeu. A etiqueta que falta vem depois.
4. A busca do alto faz a mesma procura, com a mesma resposta guardada.
5. Os outros nomes das 1.998 palavras que Contagem já comprou vão no pacote (`contato/dados/nomes_da_coisa.jsonl`). A cópia das 23:50 os põe na tabela das respostas guardadas, e a primeira busca por uma delas não espera o modelo. `python -m scripts.nomes_prontos --banco URL` faz o arquivo no Mac, pela assinatura.
6. O que entra na lista não tira do lugar o que está debaixo do mouse, nem no fim da página, onde não há mais o que rolar.
7. A bancada da busca mede a página nova: a lista inteira, com as perguntas dos nomes e da relação.

Medida no Mac em 27/12/2026: 52 das 62 compras mostradas em 40 buscas servem. Com o prazo ligado, a primeira lista sai em 1,8 segundo no meio e 2,6 no pior, com 1 e com 10 pessoas. Com 10 pessoas e texto novo, de 6 a 9 das 80 primeiras listas saem vazias, porque nenhuma compra tem a palavra digitada. A página diz que procura os outros nomes, e a lista inteira chega em até 5,1 segundos.

28/12/2026, depois da conferência: a lista que se completa não muda mais o que está na tela. As compras que chegam depois esperam no botão "Ver mais 2 compras", no lugar da frase da espera, e só entram na lista quando a pessoa clica. O lugar das compras de outros órgãos já nasce guardado embaixo da lista, e a barra do pé já nasce no pé da janela. Antes, o botão de continuar descia 630 pontos em 390 de largura e 416 em 1280 com o mouse a caminho, e o clique enviava outra compra. O teste compara a posição de tudo o que está à vista antes e depois da chegada, com o mouse em movimento, em 390 e 1280, no motor do Safari e no do Chrome.

A palavra com letra errada e a busca vazia, em 28/12/2026:

- A palavra que não existe nos títulos nem nos itens é trocada, antes da IA, pela mais próxima que existe (contato/palavra_certa.py). Vale 1 letra de diferença, e 2 na palavra de 8 letras ou mais. A que existe nunca é trocada.
- O pedido e a busca do alto, em Contagem e em outros órgãos, partem do mesmo texto corrigido. A página diz "Procurando por poste de concreto."
- A ida ao banco (compras_para_escolher.corrigir) só sai quando há palavra que o pacote não conhece.
- A compra que uma resposta do modelo diz que serve e a outra diz que não não aparece. Quando nada em Contagem serve, a página avisa e procura sozinha em outros órgãos.
- A compra que não foi perguntada ao modelo não aparece quando ele respondeu sobre as outras. Em "gasolina", ele recusava as 6 primeiras, e 3 de baixo apareciam sem leitura.

31/12/2026, depois da segunda conferência. Não muda o banco.

- A escolha dos documentos lê pelo índice, e só um balde de cada palavra. O banco lia as palavras de todos os documentos, e a lista demorava até 2,6 segundos. Em 96 buscas, a procura nos itens com os outros nomes foi de 0,77 para 0,07 segundo no meio, com o mesmo resultado.
- A lista com os outros nomes vai ao modelo assim que os nomes chegam, sem esperar a primeira. A página responde sempre antes de 3 segundos.
- A frase em que a empresa contratada dá alguma coisa aos empregados dela não conta mais como item comprado.
- Na busca do alto, a primeira parte sem compra diz que a procura continua, e a lista que chega depois entra inteira. Antes a página dizia que não havia nenhuma e perdia as que chegavam.

31/12/2026, à tarde: a busca volta ao comportamento do `dc9c805c`, que acerta mais, e ganha um limite de 7 segundos. Não muda o banco.

- Do clique até a lista são no máximo 7 segundos: 6,2 no servidor (`PRAZO_DA_BUSCA_S`) e o resto para a rede e a página. O limite era de 19,5 segundos. O `tela.js` manda em `passou` quanto a pessoa já esperou, e os dois pedidos da mesma busca dividem o mesmo prazo.
- Quando a busca não termina, a página mostra a lista da busca de antes: as compras mais perto do pedido, com a que o modelo aponta na frente (`_as_mais_perto`, em contato/tela_compras_parecidas.py). Ela começa a ser feita 2,2 segundos antes do prazo, sai sem aviso e não é trocada depois. Vale também quando o modelo, o vetor ou a leitura dos documentos cai.
- Sem nada para mostrar, a primeira parte da lista espera a resposta do modelo por até 4 segundos. Antes ela parava em 2,85 e a página pedia tudo outra vez.
- No pedido do resto só se paga a relação da compra que ainda pode mudar a lista, e a conta soma o que a primeira parte já gastou.
- A cesta que o sindicato manda a empresa pagar aos empregados não conta mais como item comprado. Em 346 buscas e nomes, a regra só mudou "cesta básica" e "coffee break", que mostrava o vale lanche da folha.
