## Sem tag, 27/12/2026 (branch respostas-guardadas-2026-12-27)

- Toda pergunta à IA do sistema de compras tem uma regra escrita em `contato/respostas_guardadas.py`: o que se guarda da resposta, do que a chave é
  feita, quando ela vence e quem pode vê-la (Decisão 327). O teste `tests/test_toda_pergunta_tem_regra.py` lê o código e reprova a pergunta sem regra.
- Quatro perguntas já passam pela porta única (`perguntar_uma_vez`): a compra parecida, a etiqueta de cada compra, a compra de outro órgão e o motivo
  da decisão de tribunal, que o leitor da noite lê. A mesma pergunta é respondida sem chamar o modelo.
- A chave leva a instrução inteira e o modelo. Quando uma letra da instrução muda, a pergunta é feita de novo.
- A resposta de uma prefeitura não aparece na outra. Na tabela `resposta_guardada_do_modelo`, a prefeitura sai do cadastro de quem pede. No arquivo da
  nuvem que some em 1 dia, usado pela função dos outros órgãos, ela vai pelo nome curto, que a tela lê do cadastro e manda no campo `prefeitura`.
- Só se guardam os campos previstos de cada assunto, sem CPF e sem o texto da pessoa. A resposta cortada pelo tempo ou pelo teto não se guarda.
- Duas pessoas com a mesma pergunta ao mesmo tempo pagam uma vez. A segunda relê por até 2 segundos, até a resposta da primeira chegar, e sem ela
  pergunta por conta própria. A chamada que cai ou volta cortada solta a vez na hora (operação `respostas_guardadas.soltar`), e a que morre no meio
  deixa de valer em 20 segundos. O pedido só pelas palavras, que já sai atrasado, não espera.
- Os nomes da coisa que a página de compras parecidas manda à busca em outros órgãos vão assinados junto com o pedido. O campo trocado à mão vale como
  vazio, e os nomes que não vieram do modelo entram na chave: a busca guiada por eles não responde ao colega.
- A resposta que vale para todas as prefeituras só o programa grava. O pedido em nome de uma pessoa não a grava, não a esquece e não toma a vez dela, e
  o de quem não existe ou está bloqueado é recusado. O teste `tests/test_toda_pergunta_tem_regra.py` reprova quem grava na tabela por fora da porta.
- A falha ao ler a resposta guardada não derruba mais a lista das compras parecidas: a tela pergunta ao modelo.
- A operação `respostas_guardadas.esquecer` faz as respostas de um assunto deixarem de valer.
- A tela Custo de IA mostra quantas perguntas foram respondidas sem pagar, no cartão do alto, em cada linha da tabela e na planilha.
  A função dos outros órgãos não fala com o banco das compras, e quem conta a resposta que ela já tinha é a tela, pela operação
  `respostas_guardadas.contar`.
- A falha da conta ou da guarda não derruba quem pergunta: ela desfaz só o passo dela, vai para o registro da função, e a pergunta segue.
- Duas perguntas iguais sobre a lei ao mesmo tempo pagam uma vez. A segunda espera o tempo da pergunta.
- O trecho citado da decisão do tribunal só se guarda quando está, palavra por palavra, no texto da decisão.
- A escolha do item no Novo pedido também passa pela porta única (28/12/2026, lote 37). O mesmo texto não chama o modelo de novo, duas pessoas com o mesmo
  texto ao mesmo tempo pagam uma vez, e a tela Custo de IA conta as respondidas sem pagar no passo Escolha do item. A segunda pessoa espera a primeira por até
  1,2 segundo. O item pensado antes, no Mac, toma o lugar do pensado na hora, e o que saiu do Catálogo Federal deixa de valer. A chave não mudou, e o que o
  lote 36 guardou continua valendo.
