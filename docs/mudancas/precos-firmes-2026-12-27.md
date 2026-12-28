## Sem tag, 27/12/2026 (branch precos-firmes-2026-12-27)

- O preço de um item só muda quando a pessoa pede uma pesquisa nova, no botão "Pesquisar os preços de novo" da página dos preços (`precos.pedir_de_novo`). Até ela terminar vale o preço de
  antes. No fim a página mostra o valor da compra antes e depois, e dentro de cada item os preços que entraram e os que saíram, com o porquê. O pedido é uma linha nova em
  `precos_achados_do_item`, com quem pediu e quando, e nenhuma tabela mudou (`contato/pesquisa_de_precos.py`, `_historia`).
- Quando o modelo cai no meio, o preço da busca aparece escrito como provisório na lista, no item, na tabela do processo e na planilha. Quando ele volta, o preço se completa uma vez só, também na
  página que ficou aberta, e a página avisa. O item em que a pessoa já mexeu, e a compra que ela já enviou, não mudam sem ela pedir. Enquanto ela escreve num item provisório, a página
  espera, e a tentativa que já tinha começado para na chamada em que está.
- O julgamento do modelo fica guardado por par (o item e a compra comparada), na tabela `resposta_guardada_do_modelo`. O nome da resposta leva a prefeitura, pelo número dela no banco, e a faixa da quantidade
  (1, 2 a 12, 13 a 999, 1.000 ou mais), que também entra na pergunta no lugar do número. A segunda pesquisa não paga nada, e outra secretaria da mesma prefeitura também não.
- A resposta que não chegou, a cortada e o tipo do item com menos de três votos não se guardam. Quando o modelo cai no meio, o que ele já respondeu fica, e a chamada seguinte só pergunta o resto.
- Duas páginas abertas ao mesmo tempo fazem cada pergunta uma vez só. A segunda espera, sem pagar.
- A carga dos preços deixa no máximo 64 kB na lista de espera do índice das palavras (`contato/precos_no_banco.py`). Eram até 4 MB, e cada procura relia a lista inteira.
