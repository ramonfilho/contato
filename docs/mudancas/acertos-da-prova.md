## Sem tag, 31/12/2026 (branch acertos-da-prova)

**Acertos que a prova no ar pediu antes do teste de 04/01/2027.**

- O pedido só abre com item escolhido para o texto da linha. Quem clica em Abrir pedido antes de a escolha do modelo chegar vê que o sistema está escolhendo, e o pedido abre sozinho quando ela chega. Se ela não chega em 3 segundos, as opções ficam à vista e a pessoa confirma. A função do banco também recusa o item sem quem o escolheu (`c_n` na página, `escolha` em `pedido.abrir`), e por isso a tela e a função sobem juntas.
- O texto trocado enquanto a consulta do texto de antes ainda corria ficava sem o aviso de que o item precisa ser conferido. Agora a página pergunta também pelo texto novo.
- A dotação mora num lugar só, o complemento do pedido (`contato/dotacao_da_compra.py`). Quem corrige o código numa parte muda a requisição, a tabela da Previsão de Recursos, o PDF, o edital e a minuta. Trocada depois de a CCOAF responder que há dinheiro, a compra volta para a requisição com o motivo na tela, e a resposta de antes deixa de valer. O termo aprovado que ainda diz a verba de antes não segue para o edital.
- A requisição diz o dia da compra que a pessoa confirmou no Complete o pedido, quando a página da compra não tem outro prazo.
- O código da dotação é lido com ponto, espaço ou hífen, sem a natureza da despesa ou com a fonte no fim (`contato/codigo_da_dotacao.py`). Escrever a mesma dotação de outro jeito não derruba a resposta da CCOAF. O Complete o pedido recusa o código que o sistema não lê, e o campo com duas dotações. O número que sobra fora do código lido, como em `2110 Codigo 33.90.30.00 Fonte: 01500000`, também é recusado, no Complete o pedido e na correção de uma parte, e a página diz como escrever. O dia, o valor, o prazo e o número da lei na mesma frase não contam.
- O item que a pessoa marca enquanto a consulta do texto novo ainda corre é o que fica. A resposta que saiu com o item de antes não o troca mais.
- O documento do pedido, a requisição e o mapa de preços não saem em PDF enquanto falta um campo que alguém ainda pode preencher, e a página diz o que falta e quem responde. Depois que o texto não muda mais (a requisição aprovada, e o pedido depois da pesquisa de preços), o PDF sai com a falta marcada, porque a CCOAF precisa dele para responder.
- O cálculo do sentido, na busca das compras parecidas, lê as 300 primeiras letras do pedido. As palavras e o modelo continuam lendo o texto inteiro.
- Sem migração.
