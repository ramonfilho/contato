## Sem tag, 25/12/2026 (branch documento-de-fora-chega-ao-redator-2026-12-24)

- A busca em outros órgãos achava a compra, e o documento dela quase nunca chegava ao redator. A leitura (`contato/entrega_do_edital_de_fora.py`) passa a procurar o termo de referência e o
  estudo técnico também dentro do arquivo do edital, do aviso ou de um ZIP, até 2 arquivos por compra. Quem diz onde o documento começa e acaba é a separação das compras de Contagem
  (pacote 405, que este ramo traz por baixo), e só vale o que ela dá por certo.
- O sistema abre o documento de até 10 compras iguais ou parecidas, uma de cada vez, e para quando 3 o têm. Antes olhava só as 3 primeiras. Uma compra não depende da outra: a que o portal
  recusa, não responde em 12 segundos ou leva mais de 40 fica anotada por 2 minutos na pasta `textos_de_fora/falhas/` do balde, e a fila segue. Só pedidos demais (429) e a página de verificação
  param tudo na hora. A compra que saiu do portal (404 na lista de arquivos) conta como sem o documento. Quem espera a vez deixa um recado, e a fila de reserva de outra pessoa cede.
- Os cartões de outros órgãos só aparecem quando a ordem está decidida: assim que se acha a primeira compra igual que tem o documento, ou aos 20 segundos da busca, com as frases de espera até lá.
  Depois que aparecem, nada troca de lugar nem de seleção sem o clique da pessoa, e o que chega depois só muda a etiqueta do próprio cartão. As que o sistema acha depois são oferecidas numa linha
  de lugar reservado ("Achamos mais 2 compras com termo de referência que serve de modelo", com o botão "Mostrar na lista"). O clique na compra que já vem selecionada conta como escolha. As compras
  de Contagem não esperam por isso, e a que está debaixo do mouse continua debaixo dele quando as de fora entram.
- Cada cartão de fora diz o que a compra é ("Mesma coisa que o pedido", "Parecida com o pedido" ou "Sem relação com o pedido") e se tem o documento da vez.
- A função dos outros órgãos caía ao ler um PDF com uma página sem texto, porque a leitura importava a pdfminer, que não vai no pacote dela. O import passou para dentro do `try`, e
  `tests/test_so_com_os_pacotes_da_nuvem.py` roda o caminho das funções recusando todo pacote que o zip delas não leva.
- O Word antigo (.doc de 97 a 2003) e o RTF passam a ser lidos (`contato/texto_do_doc.py`, só com a biblioteca do Python).
- O ZIP que está dentro de outro ZIP é aberto (`contato/referencia_ao_plano.py`), até o terceiro nível e com os limites de sempre somados: 20 arquivos e 60 MB. O que está solto é lido antes, para
  nada do que se lê hoje ficar de fora. O de dentro que tem senha ou está estragado conta como não lido, sem derrubar a rodada da noite.
- O arquivo que traz um quarto ou menos das palavras raras do objeto da compra não chega (`FRACAO_DO_OBJETO_DE_FORA`, do 405), para barrar o de outra compra publicado por engano.
- A busca de fora sai com o pedido inteiro e com até 3 nomes da coisa, que o modelo dá numa pergunta curta (`SISTEMA_DOS_NOMES`). O modelo diz todas as que são a mesma coisa (até 12) e as que são
  só parecidas (até 6), e separa o serviço do material (`SISTEMA_DE_FORA`). As que só uma das respostas dele citou fecham a lista das 10. Ele lê as primeiras 1.000 letras de cada objeto.
- O edital aberto diz a forma da compra (`forma_do_edital`), e a regra das Decisões 143 e 144 passa a valer também para a compra que só aparece pelo contrato, que vinha sem a forma. A regra não mudou.
- A regra da Decisão 203 (primeiro as que costumam ter o documento, pela forma da compra) passa a valer também para o termo e o estudo. O que uma consulta descobriu antes de 25/12/2026 como "não
  tem" deixa de valer, porque a procura era outra (`JEITO_DE_PROCURAR` em `contato/deposito_de_um_dia.py`).
- As compras de Contagem ficam como no ar: a mesma pergunta ao modelo, a mesma ordem e os mesmos cartões, letra por letra.
- Nenhuma migração, tabela, variável ou recurso novo na nuvem. Mudam a função da tela, a função `carga-mapa-compras-edital-de-fora` e o que o 405 já muda.
- Medida em 52 pedidos sorteados de coisa que Contagem nunca comprou, sem que ninguém lesse os textos, na conta da medida independente: 47 terminam com pelo menos uma compra que serve de modelo, com o
  documento inteiro. Em 43 ela está entre as 3 que aparecem, e em 4 entre as que a página oferece depois. Os cartões aparecem em 8,8 segundos na mediana e 20 no pior caso.
- Testes: `tests/test_entrega_do_edital_de_fora.py`, `tests/test_deposito_de_um_dia.py`, `tests/test_juiz_da_base_de_leitura.py`, `tests/test_referencia_ao_plano.py`, `tests/test_texto_do_doc.py`,
  `tests/test_so_com_os_pacotes_da_nuvem.py`, `tests/test_compras_para_escolher.py`, `tests/test_porta_do_cpf.py` e `tests/test_espera_no_navegador.py`, que só roda no Mac, no motor do Chrome e no
  do Safari (`CONTATO_TESTE_NAVEGADOR=webkit`).
