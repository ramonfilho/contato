## Sem tag, 31/12/2026 (branch acertos-da-prova)

**Acertos que a prova no ar pediu antes do teste de 04/01/2027.**

- O pedido só abre com item escolhido para o texto da linha. Quem clica em Abrir pedido antes de a escolha do modelo chegar vê que o sistema está escolhendo, e o pedido abre sozinho quando ela chega. Se ela não chega em 3 segundos, as opções ficam à vista e a pessoa confirma. A função do banco também recusa o item sem quem o escolheu (`c_n` na página, `escolha` em `pedido.abrir`), e por isso a tela e a função sobem juntas.
- O texto trocado enquanto a consulta do texto de antes ainda corria ficava sem o aviso de que o item precisa ser conferido. Agora a página pergunta também pelo texto novo.
- A dotação mora num lugar só, o complemento do pedido (`contato/dotacao_da_compra.py`). Quem corrige o código numa parte muda a requisição, a tabela da Previsão de Recursos, o PDF, o edital e a minuta. Trocada depois de a CCOAF responder que há dinheiro, a compra volta para a requisição com o motivo na tela, e a resposta de antes deixa de valer. O termo aprovado que ainda diz a verba de antes não segue para o edital.
- A requisição diz o dia da compra que a pessoa confirmou no Complete o pedido, quando a página da compra não tem outro prazo.
- O documento do pedido, a requisição e o mapa de preços só saem em PDF com todos os campos preenchidos. A página diz o que falta e quem responde, antes do PDF.
- O cálculo do sentido, na busca das compras parecidas, lê as 300 primeiras letras do pedido. As palavras e o modelo continuam lendo o texto inteiro.
- Sem migração.
