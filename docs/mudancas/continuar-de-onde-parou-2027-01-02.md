## Sem tag, 02/01/2027 (branch continuar-de-onde-parou-2027-01-02)

**Quem passou para a segunda tela tem a compra salva, com a fase 1 completa, e continua de onde parou.**

- Na lista Compras e na página da compra, o botão de quem está com a vez se chama Continuar. Ele abre o Complete o pedido enquanto ele não foi confirmado, e depois a etapa de agora (`continua_em` em `contato/tela_da_compra.py`).
- Até a confirmação, a lista, a faixa do alto e a página da compra dizem "Falta conferir este pedido.". A escolha do modelo aparece na página da compra só depois dela.
- Quem não está com a vez, e a compra que já está pronta, continuam com Abrir a compra.
- O nome da compra usa o que a pessoa escreveu: "100 bolas de tênis de mesa e propulsor da Starship". Com três itens ou mais, diz os dois primeiros e quantos faltam. A unidade que não é "unidade" vem entre parênteses. O CPF não aparece.
- O nome é lido dos itens na hora, e por isso muda também nas compras já abertas. O `titulo` gravado não muda, e os documentos continuam com ele. A busca da lista acha pelos dois nomes.
- Sem migração e sem dado novo no banco. Na lista são duas leituras a mais, por chave.
