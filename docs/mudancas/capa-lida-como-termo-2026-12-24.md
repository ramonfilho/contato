## Sem tag, 25/12/2026 (branch capa-lida-como-termo-2026-12-24)

- A separação do PDF da compra em partes passa à regra versão 4 e muda de princípio (`contato/partes_do_documento_da_compra.py`). Até aqui a parte era reconhecida pela forma do título, cada órgão
  escreve o título de um jeito, e duas conferências seguidas acharam formas novas. Agora ela é reconhecida pelos assuntos que traz (`contato/assuntos_do_documento.py`), tirados do que a Lei 14.133
  manda cada documento trazer. O título, a numeração que volta ao 1, o contador de páginas e as assinaturas só dizem onde um documento pode começar (`contato/bordas_do_documento.py`), e o programa
  escolhe para o arquivo inteiro os cortes de menor custo.
- O redator só recebe parte segura. Ficam duvidosas a folha de rosto, a segunda cópia do mesmo documento, o arquivo publicado pela metade, a parte com página sem texto no corpo e o arquivo que não
  fala do objeto da compra. Este último é conferido no banco, na gravação, e pega o edital que o órgão publicou na compra errada.
- O gabarito fica guardado como dado e passa a ser a medida de qualquer mudança (`tests/fixtures/separacao_das_compras/`, medido por `scripts/gabarito_da_separacao.py`): a página de começo e de fim de
  cada edital, termo e estudo que existe nos arquivos de 682 compras da prefeitura e de outros órgãos, sem texto de documento.
- Na prefeitura chegam certos os 481 editais, os 484 termos e os 85 estudos que existem nos arquivos, e nenhum dos 9 que não podem chegar. Com a regra que está no ar são 420, 263 e 18, e 189 partes
  chegam com a página errada ou sem ser o documento. Em 77 compras de outros órgãos que não ajudaram a escrever a regra, medidas uma vez, chegam certos 116 de 129 documentos. A regra do ar acerta 70.
- Lista de correções por compra, para o erro que é só de um arquivo antigo (`contato/correcao_das_partes.py` e `contato/partes_corrigidas_a_mao.json`): 9 documentos, com as páginas conferidas a olho. A
  correção só vale para o texto que foi conferido. Lista mudada pede número novo da regra, e um teste cobra isso.
- As partes ganham `vale` em `partes_do_documento_da_compra.buscar` e em `compras_para_escolher.modelo`: quando a compra tem mais de um termo seguro, vale o último publicado que está inteiro.
- Operação nova na função do banco, `partes_do_documento_da_compra.refazer`: separa de novo, do texto guardado, os documentos separados por uma regra mais velha, um lote por chamada. O leitor da
  noite a chama antes da fila, então a regra nova chega sozinha ao que já estava separado. A separação antiga vai inteira para `parte_do_documento_da_compra_substituida`. O documento que dá erro fica com
  a separação que tinha e não para os outros.
- O leitor passa a baixar o termo e o estudo publicados com outro tipo ("Outros Documentos", ato que autoriza a contratação direta), pelo título (`contato/nome_do_arquivo_da_compra.py`). A
  mesma regra vale na busca fora de Contagem e na entrega do edital de fora, que passa a aceitar também o tipo projeto básico quando o pedido é o termo.
- Campo novo `sem_termo_antes_de` no disparo à mão do leitor da noite: pede de novo a lista de arquivos das compras sem termo seguro, uma vez cada. A hora que ainda não chegou é recusada.
- A compra que o portal recusa duas vezes, em rodadas diferentes, vai para a lista `recusadas_pelo_portal` de `documentos_da_compra.contar`, e a rodada segue nas outras. Antes toda rodada parava na
  mesma compra. A operação nova é `documentos_da_compra.anotar_recusa`. A rodada sai com a saída 3, que manda o e-mail do alarme, e o texto do e-mail diz isso (`carga_mapa/terraform/alerta.tf`).
- A marca de cortado (`truncado`) passa a valer também para o ZIP e o RAR com documentos que a leitura não abriu, e chega ao texto que parou no teto antes de a marca existir. A última parte do
  texto cortado fica duvidosa.
- Nenhuma migração, tabela ou recurso novo na nuvem. Mudam a função do banco, a imagem do leitor da noite, a função `carga-mapa-compras-edital-de-fora` e o texto do e-mail do alarme.
- Testes: `tests/test_partes_do_documento_da_compra.py`, `tests/test_assuntos_do_documento.py`, `tests/test_gabarito_da_separacao.py`, `tests/test_correcao_das_partes.py`, `tests/test_partes_no_banco.py`,
  `tests/test_compras_para_escolher.py`, `tests/test_nome_do_arquivo_da_compra.py`, `tests/test_documentos_da_compra.py`, `tests/test_documentos_diarios_na_nuvem.py`, `tests/test_leitor_da_noite.py` e
  `tests/test_disparo_manual_leitor_da_noite.py`.
