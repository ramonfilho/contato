## Sem tag, 01/01/2027 (branch eliminar-linha-do-pedido)

**No Novo pedido, cada linha preenchida ganha o botão Eliminar.**

- Um clique tira a linha na hora, e ela sai também do envio e do rascunho. A consulta dela que ainda corre é largada, e a resposta que chega depois não volta para a tela.
- As outras linhas ficam com o texto, a quantidade, a unidade e o item que tinham, na mesma ordem. As de baixo mudam só de número, inclusive na resposta que saiu com o número de antes (`numerar` e `eliminar` no `tela.js`).
- A única linha da página fica vazia. A linha sem texto e sem quantidade não mostra o botão.
- Pelo teclado, o cursor segue para o texto da linha que ficou no lugar. O segundo clique de um clique duplo não elimina a linha seguinte.
- Quem já clicou em Abrir pedido não espera mais pela linha eliminada.
- No teto de 50 linhas, o botão Mais uma linha vem escondido, em vez de não vir, e aparece quando uma linha é eliminada.
- Sem JavaScript, o botão Eliminar não aparece. Para tirar a linha, a pessoa apaga o texto e a quantidade, como antes.
- Só tela, sem migração. Testes em `tests/test_pedido_no_navegador.py`.
