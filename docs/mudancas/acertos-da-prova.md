## Sem tag, 31/12/2026 (branch acertos-da-prova)

**Acertos que a prova no ar pediu antes do teste de 04/01/2027.**

- O pedido só abre com item escolhido para o texto da linha. Quem clica em Abrir pedido antes de a escolha do modelo chegar vê que o sistema está escolhendo, e o pedido abre sozinho quando ela chega. Se ela não chega em 3 segundos, as opções ficam à vista e a pessoa confirma. A função do banco também recusa o item sem quem o escolheu (`c_n` na página, `escolha` em `pedido.abrir`), e por isso a tela e a função sobem juntas.
- O texto trocado enquanto a consulta do texto de antes ainda corria ficava sem o aviso de que o item precisa ser conferido. Agora a página pergunta também pelo texto novo.
- A dotação mora num lugar só, o complemento do pedido (`contato/dotacao_da_compra.py`). Quem corrige o código numa parte muda a requisição, a tabela da Previsão de Recursos, o PDF, o edital e a minuta. Trocada depois de a CCOAF responder que há dinheiro, a compra volta para a requisição com o motivo na tela, e a resposta de antes deixa de valer. O termo aprovado que ainda diz a verba de antes não segue para o edital.
- A requisição diz o dia da compra que a pessoa confirmou no Complete o pedido, quando a página da compra não tem outro prazo.
- O código da dotação é lido num lugar só, `contato/codigo_da_dotacao.py`, e toda escrita vira a mesma forma antes de ser comparada e gravada, como `1131.10.301.0016.2110.33903000.01500000`. Valem ponto, espaço, hífen, barra, tudo junto, a unidade como `1.13.1`, o programa sem os zeros, o nome da ação no meio e o quadro colado de uma planilha. O código sem a unidade recebe a que a lei do orçamento dá para a ação, ou a que a compra já tinha quando a lei não está no banco. No Complete o pedido, a unidade continua obrigatória.
- Escrever a mesma dotação de outro jeito não derruba a resposta da CCOAF. O que o sistema não lê é recusado, e a página diz como escrever: o número que sobra fora do código, como `ficha 245`, e o código da compra trocado por um pedaço dele, como `1131.2111`. O dia, o valor, o prazo, a quantidade e o número da lei, do processo ou da reserva na mesma frase não contam.
- O campo Outra dotação aceita 200 letras, porque o quadro da prefeitura colado inteiro era cortado em 80.
- O item que a pessoa marca enquanto a consulta do texto novo ainda corre é o que fica. A resposta que saiu com o item de antes não o troca mais.
- O documento do pedido, a requisição e o mapa de preços não saem em PDF enquanto falta um campo que alguém ainda pode preencher, e a página diz o que falta e quem responde. Depois que o texto não muda mais (a requisição aprovada, e o pedido depois da pesquisa de preços), o PDF sai com a falta marcada, porque a CCOAF precisa dele para responder.
- O cálculo do sentido, na busca das compras parecidas, lê as 300 primeiras letras do pedido. As palavras e o modelo continuam lendo o texto inteiro.
- Sem migração.
