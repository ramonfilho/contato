## Sem tag, 25/12/2026 (branch documento-de-fora-chega-ao-redator-2026-12-24)

- A busca em outros órgãos achava a compra, e o documento dela quase nunca chegava ao redator. A leitura (`contato/entrega_do_edital_de_fora.py`) passa a procurar o termo de referência e o
  estudo técnico também dentro do arquivo do edital, do aviso ou de um ZIP, até 2 arquivos por compra. Quem diz onde o documento começa e acaba é a separação das compras de Contagem
  (pacote 405, que este ramo traz por baixo), e só vale o que ela dá por certo.
- O sistema abre o documento das 3 compras da tela, uma de cada vez. Só quando nenhuma da mesma coisa que o pedido o tem ele abre as de reserva, até 12, e para quando 3 delas o têm. A só parecida que
  o tem não segura a reserva: num pedido da medida, a compra certa ficava ali sem ser aberta. Uma compra não depende da outra: a que o portal
  recusa, não responde em 12 segundos ou leva mais de 40 fica anotada por 2 minutos na pasta `textos_de_fora/falhas/` do balde, e a fila segue. Só pedidos demais (429) e a página de verificação
  param tudo na hora. A compra que saiu do portal (404 na lista de arquivos) conta como sem o documento. Quem espera a vez deixa um recado, e a fila de reserva de outra pessoa cede.
- Os cartões de outros órgãos aparecem assim que a busca responde, na ordem final, no lugar que a espera já guardava para eles. Dali em diante nada da página anda, e o que o
  sistema descobre só troca a etiqueta do próprio cartão: tem o documento, não tem ou ainda está vendo. Nenhuma de fora vem selecionada enquanto a conferência corre, porque a que vinha terminava sem
  o documento em 13 de 29 pedidos. Quando ela acaba, e a pessoa ainda não escolheu, a primeira que tem o documento fica selecionada. Se nenhuma tem, nenhuma fica, e a página diz. Sem compra
  selecionada, o botão de continuar diz "Escolha uma compra". Se nenhum dos 3 tem e outra compra da mesma coisa tem, a frase
  logo abaixo deles diz, com o botão "Pôr na lista" numa linha só dele, para ele não sair do lugar quando a frase cresce. A só parecida é oferecida depois de se saber que nenhuma da mesma coisa tem, e a frase diz que ela é parecida. O clique na compra que a página
  selecionou conta como escolha, também na segunda aba do mesmo processo, e quem não clica não troca a escolha que já fez. A versão que segurava os cartões até achar o documento ficou de fora: ela passava de 3 segundos em todos os pedidos
  (Decisão 238).
- Cada cartão de fora diz o que a compra é ("Mesma coisa que o pedido", "Parecida com o pedido" ou "Sem relação com o pedido") e se tem o documento da vez.
- A função dos outros órgãos caía ao ler um PDF com uma página sem texto, porque a leitura importava a pdfminer, que não vai no pacote dela. O import passou para dentro do `try`, e
  `tests/test_so_com_os_pacotes_da_nuvem.py` roda o caminho das funções recusando todo pacote que o zip delas não leva.
- O Word antigo (.doc de 97 a 2003) e o RTF passam a ser lidos (`contato/texto_do_doc.py`, só com a biblioteca do Python).
- O ZIP que está dentro de outro ZIP é aberto (`contato/referencia_ao_plano.py`), até o terceiro nível e com os limites de sempre somados: 20 arquivos e 60 MB. O que está solto é lido antes, para
  nada do que se lê hoje ficar de fora. O de dentro que tem senha ou está estragado conta como não lido, sem derrubar a rodada da noite.
- O texto com menos de 1.500 letras e sem as seções do documento conta como sem o documento (`MENOR_DOCUMENTO`). Dos 5 assim entre as compras medidas, 4 eram só o anúncio da compra ou a
  assinatura de um PDF de imagem, e a página parava neles em vez de procurar outra.
- O arquivo que traz um quarto ou menos das palavras raras do objeto da compra não chega (`FRACAO_DO_OBJETO_DE_FORA`, do 405), para barrar o de outra compra publicado por engano.
- A busca de fora sai com o pedido inteiro e com até 3 nomes da coisa, que o modelo dá numa pergunta curta (`SISTEMA_DOS_NOMES`), feita 5 vezes ao mesmo tempo e junto da busca de Contagem: a página
  já chega com os nomes, e a busca de fora não espera por eles. No Trocar e na página da escolha, onde não há busca de Contagem, o `tela.js` os pede assim que a página abre. A procura é uma só
  (`buscar_por_nomes`, em `contato/indice_de_fora.py`), com as mesmas leituras da busca com um texto. Uma busca para cada nome fazia quatro vezes as leituras e somava 0,3 segundo.
- A pergunta que diz quais compras são a mesma coisa (`SISTEMA_DE_FORA`) perdeu a frase solta com o motivo e pede todas as iguais, na ordem da lista, e até 6 parecidas. Com o mesmo acerto, ela
  responde no tempo da que está no ar, e a anterior levava 0,6 segundo a mais. São 5 perguntas ao mesmo tempo, e decidem as 3 primeiras que chegam, porque esse era o passo que mais mudava de uma
  vez para a outra. O modelo lê as primeiras 400 letras de cada objeto.
- Além das 30 primeiras, o modelo lê até 10 compras da mesma busca que a forma diz que costumam ter o documento e até 6 da compra mais comum que faz o mesmo papel, para o pedido que ninguém comprou.
  Entre as compras que só aparecem pelo contrato, a de valor acima do limite da dispensa vem antes. No edital de dispensa e no de credenciamento, a busca leva também a palavra da forma, porque
  só pelo nome da coisa ela trazia os pregões, que a regra das Decisões 143 e 144 recusa.
- O edital aberto diz a forma da compra (`forma_do_edital`), e a regra das Decisões 143 e 144 passa a valer também para a compra que só aparece pelo contrato, que vinha sem a forma. A regra não mudou.
  A leitura exige a palavra inteira ("indispensável" não é dispensa) e procura o nome do processo ("pregão eletrônico nº"), e a modalidade que o portal informa vale antes dela. O credenciamento
  ganha da inexigibilidade também quando não traz o número dele.
- A resposta do modelo que repete o texto da pergunta no lugar dos números deixa de contar como "nenhuma igual" (11 de 3.892). As perguntas que falharam ficam no registro da função
  (`falhas_do_modelo`), porque com 2 das 5 recusadas nada muda na página.
- A regra da Decisão 203 (primeiro as que costumam ter o documento, pela forma da compra) passa a valer também para o termo e o estudo. O que uma consulta descobriu antes de 25/12/2026 como "não
  tem" deixa de valer, porque a procura era outra (`JEITO_DE_PROCURAR` em `contato/deposito_de_um_dia.py`).
- As compras de Contagem ficam como no ar: a mesma pergunta ao modelo, a mesma ordem e os mesmos cartões, letra por letra.
- Nenhuma migração, tabela, variável ou recurso novo na nuvem. Mudam a função da tela, a função `carga-mapa-compras-edital-de-fora` e o que o 405 já muda.
- A medida, em 52 e em 29 pedidos sorteados de coisa que Contagem nunca comprou, com as duas rodadas, está no texto do pacote 411.
- Testes: `tests/test_entrega_do_edital_de_fora.py`, `tests/test_deposito_de_um_dia.py`, `tests/test_juiz_da_base_de_leitura.py`, `tests/test_referencia_ao_plano.py`, `tests/test_texto_do_doc.py`,
  `tests/test_so_com_os_pacotes_da_nuvem.py`, `tests/test_compras_para_escolher.py`, `tests/test_porta_do_cpf.py` e `tests/test_espera_no_navegador.py`, que só roda no Mac, no motor do Chrome e no
  do Safari (`CONTATO_TESTE_NAVEGADOR=webkit`).
