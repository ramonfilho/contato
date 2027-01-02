## Sem tag, 02/01/2027 (branch continuar-mesmo-assim-2027-01-02)

**No Novo pedido, o botão que segue sem item do catálogo diz o que faz e mostra que o clique valeu.**

- O defeito: na linha que o catálogo não achou, o botão já nascia cheio, como se estivesse apertado. O clique gravava a escolha, e nada mudava na tela.
- Quando o catálogo não acha nada, o botão se chama Continuar mesmo assim. Quando acha, e a pessoa não quer, ele se chama Continuar sem este item. O nome Criar pedido com outro item saiu.
- Depois do clique, a linha diz "Escolha aceita. O pedido segue com o texto que você escreveu, sem item do Catálogo Federal.", e o mesmo botão vira Voltar atrás, que devolve o que a linha tinha (`voltarAtras` no `tela.js`). O segundo clique de um clique duplo não desfaz o primeiro.
- A linha não achada continua a não segurar o Abrir pedido, com ou sem o clique. Enquanto o modelo do item ainda procura, em até 4 segundos, o clique já libera o botão.
- A escolha continua na linha quando a página abre de novo com o rascunho.
- Só tela, sem migração e sem mudança de IA. Testes em `tests/test_pedido_no_navegador.py`.
