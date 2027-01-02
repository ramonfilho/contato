## Sem tag, 02/01/2027 (branch complete-o-pedido-inteiro)

**Complete o pedido: tudo o que está construído da página, num pacote só, para ela ser vista inteira antes de ir ao ar. Nenhuma IA muda, e não há migração.**

- Junta o PR 529 (o desenho da página), os três ajustes com o aviso de quando a IA não ordena as verbas, e o PR 530 (a divisão por tamanho). Cada parte tem a sua nota nesta pasta.
- `contato/tamanhos_de_compras.py` é o do PR 530. Os dois testes que tinham o mesmo nome nos dois pacotes ficaram só na forma dele.
- O texto do edital e do termo de obra não muda neste pacote.
- A compra antiga, sem endereço nem motivo gravados, e a que está pronta para publicar não leem mais que os dois ainda mudam (`_o_que_completa`, em `contato/tela_da_compra.py`).
- O roteiro da prova de cliques (`scripts/prova_das_telas/telas.txt`) responde à pergunta do plano anual e espera a página da compra. A prova abre a tela de novo quando a opção clicada antes escondeu o botão seguinte.
