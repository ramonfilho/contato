## Sem tag, 01/01/2027 (branch detalhe-que-muda-o-preco)

**No Novo pedido, o item genérico do Catálogo Federal ganha uma pergunta: a do detalhe que mais separa o preço nas compras publicadas dele. Sem modelo de IA. A pergunta nasce desligada.**

- A conta (`contato/conta_dos_detalhes.py`, rodada à mão por `scripts/detalhes_do_preco.py` sobre uma cópia da base de preços) lê o texto de cada compra, separa medida, tamanho, tipo e número, e compara o preço do
  meio de quem diz um valor com o de quem diz outro. O resultado fica em `contato/dados/detalhes_do_preco.json`, sem nome de órgão nem de empresa.
- O que engana sai antes: só se compara a mesma unidade de venda, a compra repetida conta uma vez, o preço antigo é corrigido pelo IPCA, e a diferença tem de aparecer também nas compras pequenas e nas
  grandes, nas antigas e nas novas, e em cada fonte. Com os detalhes sorteados entre as compras, 4 itens passam, contra 1.370 com os de verdade.
- A linha do pedido pergunta, por exemplo, "Qual a capacidade?", com até oito respostas para clicar e nenhuma marcada. Quem não responde segue. A resposta entra no fim do texto da linha, e o item fica
  (`contato/detalhe_do_preco.py`, `_detalhe_da_linha` em `contato/tela_visual.py`, `responder` no `tela.js`). Sem JavaScript, ela entra no envio (`_por_o_detalhe` em `contato/tela_do_piloto.py`).
- Não pergunta quando o texto ou o item escolhido já diz o detalhe, nem quando a linha já tem a pergunta da medida que falta.
- Para ligar: o número em `MUDA_O_PRECO` (`contato/detalhe_do_preco.py`), que ainda está vazio, e a variável `PEDIDO_DETALHE_DO_PRECO` com o valor `sim` na função da tela. Falta um dos dois, e a página é a de antes.
- Sem migração. Testes em `tests/test_conta_dos_detalhes.py`, `tests/test_detalhe_do_preco.py` e `tests/test_detalhe_no_navegador.py`.
