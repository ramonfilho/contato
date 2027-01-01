## Sem tag, 01/01/2027 (branch detalhe-que-muda-o-preco)

**No Novo pedido, o item genérico do Catálogo Federal ganha uma pergunta: a do detalhe que mais separa o preço nas compras publicadas dele. Sem modelo de IA. A pergunta está ligada, a partir de 15% de diferença.**

- A conta (`contato/conta_dos_detalhes.py`, rodada à mão por `scripts/detalhes_do_preco.py` sobre uma cópia da base de preços) lê o texto de cada compra, separa medida, tamanho, tipo, número, cor e material, e compara o preço do
  meio de quem diz um valor com o de quem diz outro. O resultado fica em `contato/dados/detalhes_do_preco.json`, sem nome de órgão nem de empresa.
- O que engana sai antes: só se compara a mesma unidade de venda, a compra repetida conta uma vez, o preço antigo é corrigido pelo IPCA, e a diferença tem de aparecer também nas compras pequenas e nas
  grandes, nas antigas e nas novas, e em cada fonte. Com os detalhes sorteados entre as compras, em três sorteios, 2, 2 e 0 itens
  passam de 15%, contra 1.035 com os de verdade. Destes, 844 ganhavam a pergunta antes da limpeza, e 588 ganham depois dela, 83 deles só pelo segundo detalhe. Em 36 ela pode ser a da cor, e em 90, a do material.
- Só serve de resposta o valor que ao menos dois itens do Catálogo dizem. Com um só, a diferença é a daquele produto, e não a do detalhe (fertilizante natural, lanterna, acessório de segurança).
- Sai a resposta que não diz nada (a definir, diversos), a cortada no meio (20 a/) e a que é a ficha de um produto (carta/ofício/a4). Se sobra uma só, não há pergunta.
- Não se pergunta a cor do aparelho elétrico, que vem com o modelo, nem o material do nome que é de muitas coisas, como ACESSÓRIO e PEÇA, nem o comprimento entre tamanhos quase iguais.
- O servidor recusa a resposta que não está na lista das perguntas, e o pedido não abre (`na_lista`).
- Quando o item escolhido já diz o primeiro detalhe, a pergunta é a do segundo, se ele também chega a 15%. Continua uma só por linha.
- A mesma medida em duas unidades é uma resposta só, a que mais compras dizem: 15 cm entra em 6 pol no alicate (`juntas`). 160 sem unidade é 16 cm. As duas não se juntam quando os preços são outros, como 25 mm e 1 pol no cano.
- As 1.155 perguntas foram lidas duas vezes, uma leitura sem ver a outra, e a lista foi limpa (`contato/dados/limpeza_das_perguntas.json`). Ficam 696 perguntas, em 588 itens. Saem 459: 297 com resposta errada ou que não se aplicam,
  104 com dúvida nas duas leituras, 44 com respostas iguais apontadas por uma leitura só, e 14 que, com as respostas iguais juntadas, não mostram mais uma diferença de 15%. Em outras 59 as respostas iguais foram juntadas (110 V e 127 V, G e grande), e o preço foi refeito.
- A limpeza vale para todos os códigos do item. Onde a primeira pergunta saiu, a segunda não toma o lugar dela: a pessoa segue sem pergunta. Quem escreve a resposta que foi juntada já disse o detalhe ("tambem", no arquivo).
- Dois casos ficam de fora pelo nome (`FORA`): a cor do forno de micro-ondas e o modelo do cateter de hemodinâmica.
- A linha do pedido pergunta, por exemplo, "Qual a capacidade?", com até oito respostas para clicar e nenhuma marcada. Quem não responde segue. A resposta entra no fim do texto da linha, e o item fica
  (`contato/detalhe_do_preco.py`, `_detalhe_da_linha` em `contato/tela_visual.py`, `responder` no `tela.js`). Sem JavaScript, ela entra no envio (`_por_o_detalhe` em `contato/tela_do_piloto.py`).
- A mesma cor e o mesmo material escritos de dois jeitos são um só (BRANCO e BRANCA, INOX e AÇO INOXIDÁVEL), e a contagem de folhas também (100, 100 UN e 100 FL): a mesma resposta não aparece duas vezes.
- A palavra solta no texto livre só diz a cor ou o material quando o item tem um rótulo só deles. "Espátula de plástico" não diz se é a lâmina ou o cabo.
- Não pergunta quando o texto ou o item escolhido já diz o detalhe, mesmo noutro rótulo (PORTA, TIPO: ALUMÍNIO, e BITOLA I no lugar de BITOLA), nem quando a linha já tem a pergunta da medida que falta.
- O corte mora num lugar só, `MUDA_O_PRECO` (`contato/detalhe_do_preco.py`). Para desligar sem publicar de novo, a variável `PEDIDO_DETALHE_DO_PRECO` com o valor `nao` na função da tela.
- Sem migração. Testes em `tests/test_conta_dos_detalhes.py`, `tests/test_detalhe_do_preco.py` e `tests/test_detalhe_no_navegador.py`.
