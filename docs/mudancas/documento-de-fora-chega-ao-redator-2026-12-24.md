## Sem tag, 25/12/2026 (branch documento-de-fora-chega-ao-redator-2026-12-24)

- A busca em outros órgãos achava a compra, e o documento dela quase nunca chegava ao redator. A leitura (`contato/entrega_do_edital_de_fora.py`) passa a procurar o termo de referência e o
  estudo técnico também dentro do arquivo do edital, do aviso ou de um ZIP, até 2 arquivos por compra. Quem diz onde o documento começa e acaba é a separação das compras de Contagem
  (pacote 405, que este ramo traz por baixo), e só vale o que ela dá por certo. O objeto da compra vai junto, para barrar o arquivo de outra compra publicado por engano.
- O arquivo que traz um quarto ou menos das palavras raras do objeto da compra não chega (`FRACAO_DO_OBJETO_DE_FORA`, do 405). Em Contagem o limite é um terço, com a lista de correções à mão
  que as compras de fora não têm.
- O ZIP que está dentro de outro ZIP é aberto, até o terceiro nível e com os limites de sempre somados: 20 arquivos e 60 MB. Vale nos três leitores que abrem ZIP: `contato/referencia_ao_plano.py`,
  o de imagem da noite (`contato/leitura_de_imagem.py`) e o da captação (`contato/fontes/pncp_assinatura.py`). O que fica sem ler num ZIP de dentro entra na conta que marca o texto como
  cortado, e o que está solto é lido antes, para nada do que se lê hoje ficar de fora.
- Uma compra de fora não depende da outra. A fila que prepara os textos parava na primeira recusa do portal, e a volta seguinte começava pela mesma compra. Agora a que o portal recusa, não
  responde em 12 segundos ou leva mais de 40 fica anotada por 2 minutos na pasta `textos_de_fora/falhas/` do balde, e a fila segue. Só pedidos demais (429) e a página de verificação param tudo
  na hora. A compra que saiu do portal (404 na lista de arquivos) conta como sem o documento.
- A busca de fora sai com o pedido inteiro e com o nome da coisa ao mesmo tempo. O nome vem da resposta que o modelo já dá na busca de Contagem, sem pergunta nova.
- O modelo da busca de fora passa a dizer todas as que são a mesma coisa (até 12) e as que são só parecidas (até 6), em vez de uma. As 3 da tela saem daí, uma de cada órgão antes da segunda
  do mesmo, e até 3 ficam de reserva. Ele lê as primeiras 1.000 letras de cada objeto, e a consulta fica abaixo de 1 centavo de dólar.
- A regra da Decisão 203 (primeiro as que costumam ter o documento, pela forma da compra) passa a valer também para o termo e o estudo. O que uma consulta descobriu antes de 25/12/2026 como "não
  tem" deixa de valer, porque a procura era outra (`JEITO_DE_PROCURAR` em `contato/deposito_de_um_dia.py`).
- Na página, cada cartão diz em palavras o que a compra é: "Mesma coisa que o pedido", "Parecida com o pedido" ou "Sem relação com o pedido". As 3 continuam na tela, na mesma ordem. O modelo
  classificava só a mais próxima. Agora a mesma resposta diz o que são as 3 primeiras da busca, que são as que completam a tela.
- O cartão de fora diz também se a compra tem o documento da vez. O sistema só sabe alguns segundos depois de mostrar os cartões, e o `tela.js` pergunta a cada 3 s (`acao=conferir`, operação nova
  `edital_de_fora.conferidas`). A que tem passa para a frente e fica marcada, se for a mesma coisa. Quando nenhuma das 3 tem, uma de reserva entra no lugar de uma delas. Depois que a pessoa mexe na
  lista, e para quem já tinha escolhido, nada muda de lugar nem de marca. A página da escolha feita também diz quando o documento não chegou. A que o portal não deixou abrir diz "Não deu para
  ver se tem termo de referência".
- O Trocar mostra a etiqueta que a página mostrou na hora da escolha. A tabela `escolha_da_compra_parecida` ganha a coluna `relacoes`, com o que o modelo disse de cada compra mostrada (migração
  0052). A escolha de antes dela sai sem a etiqueta, como hoje.
- Mudam a função da tela, a do banco do piloto, a `carga-mapa-compras-edital-de-fora`, a imagem do leitor da noite e a da captação, além do que o 405 já muda. A função de fora sobe antes da
  tela, porque a de antes recusa o campo `nome`. Nenhuma tabela, variável ou recurso novo na nuvem.
- Medida em 52 pedidos sorteados de coisa que Contagem nunca comprou, sem que ninguém lesse os textos: entre as 3 aparece uma compra da mesma coisa em 50 (eram 21), e o documento pedido de uma
  delas chega inteiro em 38 ou 39, conforme a vez (eram 7). Termo em 19 de 20, edital em 12 de 15 e estudo técnico em 7 ou 8 de 17, porque a maioria dos órgãos não publica o estudo.
- Com a primeira das três recusada pelo portal, a segunda e a terceira ficam prontas em 10,6 segundos na mediana e 20,1 no pior caso. Antes nunca ficavam, e quem escolhia uma delas esperava 3,6
  segundos na mediana e 10,3 no pior.
- Testes: `tests/test_entrega_do_edital_de_fora.py`, `tests/test_deposito_de_um_dia.py`, `tests/test_juiz_da_base_de_leitura.py`, `tests/test_referencia_ao_plano.py`,
  `tests/test_compras_para_escolher.py`, `tests/test_pncp_assinatura.py`, `tests/test_documentos_diarios_na_nuvem.py`, `tests/test_porta_do_cpf.py` e `tests/test_espera_no_navegador.py`, que só
  roda no Mac, no Chromium e no motor do Safari (`CONTATO_TESTE_NAVEGADOR=webkit`).
