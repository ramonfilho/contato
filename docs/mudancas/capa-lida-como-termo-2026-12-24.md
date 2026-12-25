## Sem tag, 25/12/2026 (branch capa-lida-como-termo-2026-12-24)

- A separação do PDF da compra em partes passa à regra versão 4 e muda de princípio (`contato/partes_do_documento_da_compra.py`). Até aqui a parte era reconhecida pela forma do título, cada órgão
  escreve o título de um jeito, e duas conferências seguidas acharam formas novas. Agora ela é reconhecida pelos assuntos que traz (`contato/assuntos_do_documento.py`), tirados do que a Lei 14.133
  manda cada documento trazer. O título, a numeração que volta ao 1, o contador de páginas e as assinaturas só dizem onde um documento pode começar (`contato/bordas_do_documento.py`), e o programa
  escolhe para o arquivo inteiro os cortes de menor custo.
- O redator só recebe parte segura. Ficam duvidosas a folha de rosto, a segunda cópia do mesmo documento, o arquivo publicado pela metade, a parte com página sem texto no corpo e o arquivo que não
  fala do objeto da compra. Este último é conferido no banco, na gravação, e pega o edital que o órgão publicou na compra errada.
- O gabarito fica guardado como dado e passa a ser a medida de qualquer mudança (`tests/fixtures/separacao_das_compras/`, medido por `scripts/gabarito_da_separacao.py`): o lugar exato em que cada
  edital, termo e estudo dos arquivos pode começar e pode acabar, sem texto de documento. Quando o corte cai no meio da página, o lugar é a página e as letras dela antes do corte. A parte que acaba
  noutro lugar está errada, mesmo que a página seja a certa.
- Na prefeitura chegam certos os 481 editais, os 484 termos e os 85 estudos que existem nos arquivos, e nenhum dos 9 que não podem chegar. A regra que está no ar acerta 411, 255 e 18, contando só a
  página, e 205 partes dela chegam com a página errada ou sem ser o documento. Em 80 compras de outros órgãos sorteadas depois da regra pronta, e medidas uma vez, chegam certos 118 de 143 documentos
  (49 de 58 editais, 44 de 56 termos e 25 de 29 estudos), e 15 partes chegam com a página ou com o nome errado. A regra do ar acerta 73.
- O arquivo tem de falar do objeto da compra. O da prefeitura traz mais de um terço das palavras do objeto, e o que a busca fora de Contagem baixa, mais de um quarto. A exigência é um valor que
  quem chama informa: `de_outra_compra(objeto, texto, fracao=FRACAO_DO_OBJETO_DE_FORA)`.
- Lista de correções por compra, para o erro que é só de um arquivo antigo (`contato/correcao_das_partes.py` e `contato/partes_corrigidas_a_mao.json`): 8 documentos, com as páginas conferidas a olho. A
  correção só vale para o texto que foi conferido. Lista mudada pede número novo da regra, e um teste cobra isso.
- As partes ganham `vale` em `partes_do_documento_da_compra.buscar` e em `compras_para_escolher.modelo`: quando a compra tem mais de um termo seguro, vale o último publicado que está inteiro.
- Operação nova na função do banco, `partes_do_documento_da_compra.refazer`: separa de novo, do texto guardado, os documentos separados por uma regra mais velha, um lote por chamada. O leitor da
  noite a chama antes da fila, então a regra nova chega sozinha ao que já estava separado. A separação antiga vai inteira para `parte_do_documento_da_compra_substituida`. O documento que dá erro fica com
  a separação que tinha e não para os outros.
- O leitor passa a baixar o termo e o estudo publicados com outro tipo ("Outros Documentos", ato que autoriza a contratação direta), pelo título (`contato/nome_do_arquivo_da_compra.py`). A
  mesma regra vale na busca fora de Contagem e na entrega do edital de fora, que passa a aceitar também o tipo projeto básico quando o pedido é o termo.
- Campo novo `sem_termo_antes_de` no disparo à mão do leitor da noite: pede de novo a lista de arquivos das compras sem termo seguro, uma vez cada. A hora que ainda não chegou é recusada.
- A compra que o portal recusa duas vezes, em rodadas diferentes, vai para a lista `recusadas_pelo_portal` de `documentos_da_compra.contar`, e a rodada segue nas outras. Antes toda rodada parava na
  mesma compra. A operação nova é `documentos_da_compra.anotar_recusa`. A rodada sai com a saída 3, que manda o e-mail do alarme, e o texto do e-mail diz em que campo do registro está cada aviso
  (`carga_mapa/terraform/alerta.tf`).
- A mesma regra passa a valer para as outras filas da noite que paravam sempre no mesmo item, e mora num lugar só (`contato/recusa_do_portal.py`). São os arquivos escaneados da leitura de imagem, a
  segunda leitura dos números deles, as edições do diário do TCE-MG e a releitura das normas de Contagem e da Câmara. A operação nova é `leitura_de_imagem.anotar_recusa`, e a lista fica em
  `recusados_pelo_portal` de `leitura_de_imagem.contar`. A edição e a norma recusadas saem no aviso da noite.
- Nos pagamentos do município (dois meses por dia) e nos PDFs do plano anual (um por ano) a ordem da leitura troca a cada dia, para a recusa de um não deixar o outro sem leitura.
- Na leitura do plano anual (`contato/compras_leitor.py`), o órgão que falha não deixa mais os outros sem leitura. Eles são lidos, e a rodada levanta o erro no fim, com os órgãos que falharam. Antes o
  órgão que falhava era sempre o primeiro da fila, porque quem nunca foi lido vai primeiro, e a rodada parava nele.
- As operações que contam recusa ou tentativa não se repetem quando a resposta do banco se perde (`contato/nova_tentativa.py`), porque a repetição contaria duas vezes.
- A marca de cortado (`truncado`) passa a valer também para o ZIP e o RAR com documentos que a leitura não abriu, e chega ao texto que parou no teto antes de a marca existir. A última parte do
  texto cortado fica duvidosa.
- Nenhuma migração, tabela ou recurso novo na nuvem. Mudam a função do banco, a imagem do leitor da noite, as funções `carga-mapa-compras-edital-de-fora` e `carga-mapa-compras-leitor` e o texto do
  e-mail do alarme.
- Testes: `tests/test_partes_do_documento_da_compra.py`, `tests/test_assuntos_do_documento.py`, `tests/test_gabarito_da_separacao.py`, `tests/test_correcao_das_partes.py`, `tests/test_partes_no_banco.py`,
  `tests/test_compras_para_escolher.py`, `tests/test_nome_do_arquivo_da_compra.py`, `tests/test_documentos_da_compra.py`, `tests/test_documentos_diarios_na_nuvem.py`, `tests/test_leitor_da_noite.py`,
  `tests/test_disparo_manual_leitor_da_noite.py`, `tests/test_recusa_do_portal.py`, `tests/test_conferencia_dos_numeros.py`, `tests/test_repasse_do_diario.py`, `tests/test_normas_atualizacao.py`,
  `tests/test_leis_federais_da_camara.py`, `tests/test_pagamentos_do_municipio.py` e `tests/test_compras_leitor.py`.
