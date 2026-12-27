# A compra parecida entra pelo nome da coisa, e a lista sai em duas partes (27/12/2026)

1. Só entra na lista a compra de Contagem que tem um nome da coisa no título ou nos itens (`contato/nomes_da_coisa.py`). O sentido só ordena quem entrou.
2. A lista sai primeiro com as compras que têm o que a pessoa digitou. Quando elas são menos de 3 e o modelo ainda não disse os outros nomes, a página pede o resto (`acao=completar`), e as novas entram no fim. O que está na tela não muda de lugar, e o aviso e a busca em outros órgãos entram abaixo.
3. Aos 2,6 segundos a lista sai com o que o modelo já respondeu. A etiqueta que falta vem depois.
4. A busca do alto faz a mesma procura, com a mesma resposta guardada.
5. `python -m scripts.nomes_prontos --banco URL` pergunta antes, no Mac e pela assinatura, os outros nomes dos substantivos do que Contagem já comprou.

Medida no Mac em 27/12/2026: 52 das 62 compras mostradas em 40 buscas servem. Com texto novo e 10 pessoas, a primeira lista sai em 1,9 segundo no meio.
