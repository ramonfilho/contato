## Sem tag, 27/12/2026 (branch item-desempate-2026-12-27)

**O desempate do item do pedido vê os itens achados pelos nomes.** No item pensado antes, no Mac (`contato/escolha_do_item.py`, `pensar_ate_o_fim`), a segunda leitura lê também os
itens que os nomes trouxeram, e a terceira, que desempatava, lia só a lista da primeira e votava sempre contra eles. Agora vale a segunda quando ela escolhe um item que só ela leu, sem
fazer a terceira pergunta. Nos 100 pedidos de ajuste o primeiro item certo passou de 82 para 85.

**As três opções aparecem só quando a dúvida é de verdade** (Ramon, 27/12/2026: "O SERVIDOR N TEM QUE FICAR LENDO NEM ESCOLHENDO NADA."). Elas precisam ser coisas diferentes para quem
compra, e não o mesmo item com outro código, e o modelo precisa ter pensado até o fim. O pensamento cortado não pergunta nada, porque o Mac pensa no texto depois. No texto novo elas passaram
de 50 para 14 dos 100 pedidos de ajuste, e no texto já pensado de 23 para 12. O preço: a conta que aceita o certo entre as opções à vista caiu de 87 para 81 no texto novo e de 89 para 86 no
texto já pensado. O primeiro item, o tempo e o custo do texto novo não mudaram.

**A conferência de comprador está pronta e desligada.** Outro modelo relê as dez opções no papel de quem compra, e a primeira que serve sem mexer vai para a frente. Nos mesmos 100
pedidos, com ela ligada, os itens que servem sem mexer passam de 75 para 81 (avaliados por um modelo que não conferiu), e o acerto contra o item da prefeitura de origem vai de 85 para 84.
Liga com `scripts/pensa_os_itens.py pensar --conferir`, e espera o Ramon dizer o que conta como certo.
