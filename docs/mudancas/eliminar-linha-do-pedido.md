## Sem tag, 01/01/2027 (branch eliminar-linha-do-pedido)

**No Novo pedido, cada linha preenchida ganha o botão Eliminar.**

- Um clique tira a linha na hora, e ela sai também do envio e do rascunho. A consulta dela que ainda corre é largada, e a resposta que chega depois não volta para a tela.
- As outras linhas ficam com o texto, a quantidade, a unidade e o item que tinham, na mesma ordem. As de baixo mudam só de número, inclusive na resposta que saiu com o número de antes (`numerar` e `eliminar` no `tela.js`).
- A única linha da página fica vazia. A linha sem texto e sem quantidade não mostra o botão.
- Pelo teclado, o cursor segue para o texto da linha que ficou no lugar. O segundo clique de um clique duplo não elimina a linha seguinte.
- O aviso do alto, como "Confira a linha 3", acompanha o número.
- No teto de 50 linhas, o botão Mais uma linha vem escondido, em vez de não vir, e aparece quando uma linha é eliminada.
- Sem JavaScript, o botão Eliminar não aparece. Para tirar a linha, a pessoa apaga o texto e a quantidade, como antes.
- Só tela, sem migração. Testes em `tests/test_pedido_no_navegador.py`.

**O desenho da página, fechado em 01/01/2027.**

- O botão que abre a página e o título dizem Novo pedido. As 9 etapas aparecem no alto, com a mesma peça das páginas da compra (`faixa_das_etapas` em `contato/tela_visual.py`), sem clique.
- Com opções à vista, nenhuma vem escolhida, também na pergunta da medida que falta. O escolhido aparece uma vez só: a lista de baixo tem só os outros itens.
- Toda linha com resultado, e a que não achou nada, mostra Procurar outro termo e Criar pedido com outro item, que substitui o Nenhum destes.
- Cada número do catálogo entra uma vez só. Na linha sem número, vale o texto igual. A página recusa e diz a linha, e o servidor confere (`_linha_repetida` em `contato/tela_do_piloto.py`).
- Abrir pedido abre no primeiro clique. Enquanto uma linha procura ou espera a escolha, o botão diz qual é e não aceita o clique. O pedido não abre mais sozinho.
- Quem muda o texto de uma linha e vai direto a Abrir pedido não perde mais o clique no Safari. A frase do botão e os avisos da linha só mudam depois que a pessoa solta o botão do mouse (`rever` e `mostrarOQueFalta` no `tela.js`).
