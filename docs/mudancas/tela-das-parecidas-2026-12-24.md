## Sem tag, 24/12/2026 (branch tela-das-parecidas-2026-12-24)

Cinco consertos na página `/compras-parecidas`.

- Aos 12 s de espera, o `tela.js` faz um segundo pedido só pelas palavras, sem largar o completo. A resposta dele fica guardada e entra aos 20 s se
  a completa não vier. No servidor, esse pedido dá até 5 s ao todo antes de seguir sem o modelo (`PRAZO_SO_PALAVRAS_S`), para voltar a tempo.
- Uma busca nova encerra a anterior, para a resposta velha não entrar por cima da nova.
- Quando a compra que vem selecionada não tem o documento da vez, a página avisa. Antes ela só avisava quando nenhuma das 3 tinha.
- A oferta de outros órgãos fica logo abaixo do aviso, antes dos cartões, e o botão diz o documento ("Procurar estudo técnico em outros órgãos").
- Quando "Procurar de novo" não traz resposta, a lista antiga volta dizendo a que pedido ela responde, e sem compra selecionada.
- "Trocar" relê as compras que estavam na tela na hora da escolha, pela operação nova `compras_para_escolher.mostradas`, sem vetor e sem modelo.
  Quando a mesma lista não pode ser repetida (escolha de outro órgão, compra que saiu da base, forma que não serve) ou a leitura passa de 3 s, a página busca como antes.
- Nenhum banco, tabela, migração ou recurso novo na nuvem. A função do banco e a da tela mudam juntas: com a do banco antiga, o Trocar busca.
- Testes: `tests/test_compras_para_escolher.py` e `tests/test_espera_no_navegador.py` (Chromium sem janela, pulado onde ele não está instalado).
