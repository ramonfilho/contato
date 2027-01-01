## Sem tag, 01/01/2027 (branch detalhe-que-muda-o-preco)

**No Novo pedido, o item genérico do Catálogo Federal ganha uma pergunta: a do detalhe que mais separa o preço nas compras publicadas dele. Sem modelo de IA. A pergunta está ligada, a partir de 15% de diferença.**

- A conta (`contato/conta_dos_detalhes.py`, rodada à mão por `scripts/detalhes_do_preco.py` sobre uma cópia da base de preços) lê o texto de cada compra, separa medida, tamanho, tipo, número, cor e material, e compara o preço do
  meio de quem diz um valor com o de quem diz outro. O resultado fica em `contato/dados/detalhes_do_preco.json`, sem nome de órgão nem de empresa.
- O que engana sai antes: só se compara a mesma unidade de venda, a compra repetida conta uma vez, o preço antigo é corrigido pelo IPCA, e a diferença tem de aparecer também nas compras pequenas e nas
  grandes, nas antigas e nas novas, e em cada fonte. Com os detalhes sorteados entre as compras, em três sorteios, 3, 3 e 0 itens
  passam de 15%, contra 1.459 com os de verdade. Destes, 1.139 ganham a pergunta, 80 deles só pelo segundo detalhe. Em 77 ela pode ser a da cor, e em 226, a do material.
- Quando o item escolhido já diz o primeiro detalhe, a pergunta é a do segundo, se ele também chega a 15%. Continua uma só por linha.
- A mesma medida em duas unidades é uma resposta só, a que mais compras dizem: 15 cm entra em 6 pol no alicate (`juntas`). As duas não se juntam quando os preços são outros, como 25 mm e 1 pol no cano.
- A cor do forno de micro-ondas não se pergunta (`FORA`).
- A linha do pedido pergunta, por exemplo, "Qual a capacidade?", com até oito respostas para clicar e nenhuma marcada. Quem não responde segue. A resposta entra no fim do texto da linha, e o item fica
  (`contato/detalhe_do_preco.py`, `_detalhe_da_linha` em `contato/tela_visual.py`, `responder` no `tela.js`). Sem JavaScript, ela entra no envio (`_por_o_detalhe` em `contato/tela_do_piloto.py`).
- A mesma cor e o mesmo material escritos de dois jeitos são um só (BRANCO e BRANCA, INOX e AÇO INOXIDÁVEL), e a contagem de folhas também (100, 100 UN e 100 FL): a mesma resposta não aparece duas vezes.
- A palavra solta no texto livre só diz a cor ou o material quando o item tem um rótulo só deles. "Espátula de plástico" não diz se é a lâmina ou o cabo.
- Não pergunta quando o texto ou o item escolhido já diz o detalhe, mesmo noutro rótulo (PORTA, TIPO: ALUMÍNIO, e BITOLA I no lugar de BITOLA), nem quando a linha já tem a pergunta da medida que falta.
- O corte mora num lugar só, `MUDA_O_PRECO` (`contato/detalhe_do_preco.py`). Para desligar sem publicar de novo, a variável `PEDIDO_DETALHE_DO_PRECO` com o valor `nao` na função da tela.
- Sem migração. Testes em `tests/test_conta_dos_detalhes.py`, `tests/test_detalhe_do_preco.py` e `tests/test_detalhe_no_navegador.py`.
