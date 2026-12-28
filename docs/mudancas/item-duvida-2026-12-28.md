## Sem tag, 28/12/2026 (branch item-duvida-2026-12-28)

**A linha pergunta a medida que falta.** Quando o modelo diz que está na dúvida (certeza abaixo de 70) e os itens que ele escolheu só mudam numa medida que o pedido não diz, a linha pergunta "Qual a
voltagem?" e mostra as medidas que o Catálogo tem, com a sugestão já marcada (`contato/medida_que_falta.py`). Quem não mexe fica com a sugestão, e nada segura o envio. Antes a tela só mostrava opção de
outro tipo ou de outro material (Decisão 319), e a dúvida de medida saía sem aviso. Contam como medida a voltagem, o tamanho (com diâmetro, comprimento, largura, altura, espessura, bitola e calibre), a
capacidade (com peso, volume, gramatura e quantidade) e a dose. A medida escrita no pedido, mesmo em outra unidade, nunca vira pergunta.

**De onde vêm as medidas.** Uma operação nova da função do banco (`pedido.medidas`) procura os itens de mesmo nome no Catálogo e fica com um por medida, o mais parecido com a sugestão e com tudo o que o
pedido diz, até oito. Ela só roda quando a pergunta vai aparecer, leva 12 milissegundos no meio e 86 no pior no banco do Mac, e cabe no mesmo prazo de 2,8 segundos. Se o banco não responde, ficam as
medidas dos itens que o modelo já leu. A pergunta fica guardada com o item, e o mesmo texto abre com ela sem pagar de novo (`contato/item_ja_escolhido.py`).

**A dúvida de cara ou coroa.** Com certeza de até 50, qualquer característica que os escolhidos dizem de modos diferentes mostra as opções: thinner de etanol ou de hidrocarboneto, encosto alto ou baixo.
Acima disso continuam só o tipo e o material. Itens que são a mesma coisa com outro código não mostram nada.

**A medida, nos 280 pedidos já gastos** (as três provas de 60 e os 100 do ajuste, com as respostas guardadas do modelo). As erradas sem aviso caíram de 19 para 9, que é 1 em 31. A pergunta aparece em 23
linhas, e em 17 delas a sugestão já era a certa, que é 1 em 16. As opções foram de 63 para 69 linhas. Das 9 que sobram, em 7 o modelo disse que tinha certeza. As regras foram escolhidas olhando estes
mesmos pedidos, e só uma prova com compras novas diz o número de verdade.

**A marca das opções aparece.** O círculo de escolha herdava o tamanho dos campos da tabela do pedido (largura inteira e 40 pixels de altura) e podia sumir. Agora ele tem 20 pixels
(`contato/tela_estatica/tela.css`), nas três opções e na pergunta.

**Para publicar:** a função do banco sobe antes da página, porque a página nova pede `pedido.medidas` e guarda a medida junto do item. Não há migração nova. `PEDIDO_TRES_OPCOES=nao` desliga também a
pergunta. O item pensado antes, no Mac (`scripts/pensa_os_itens.py`), continua só com as opções de tipo e material.
