## Sem tag, 24/12/2026 (branch capa-lida-como-termo-2026-12-24)

- A separação do PDF do edital em partes passa à regra versão 4 (`contato/partes_do_documento_da_compra.py`). O redator só recebe parte segura, e a medida na base inteira achou erro nos dois
  sentidos: 48 compras em que a folha de rosto do anexo saía como termo seguro, 3 com a página errada e 146 em que o termo verdadeiro ficava duvidoso e nunca chegava a ele.
- O que muda na regra: a parte que é só a folha de rosto fica duvidosa. O título vale abaixo do timbre, no meio da página e na página que o PDF devolve numa linha só. O fim de uma frase
  ("conforme o Termo de Referência") e a lista de anexos não abrem parte. Os anexos do próprio termo contam à parte dos anexos do edital. O termo e o estudo duvidosos passam a seguros quando o
  texto trata de 7 dos assuntos do documento e a numeração começa do 1. A parte que começa no meio da página traz só o texto dela.
- O estudo que vem como apenso, apêndice ou anexo do termo abre a parte dele, no alto ou no meio da página. A página que abre com um "ANEXO I" sem nome e traz logo o anexo seguinte, com corpo,
  não é índice. O resto da parte anterior no alto da página fica com ela, mesmo curto. O título com ponto e vírgula ao lado da seção 1, e o que vem abaixo do último item da lista de anexos, abrem.
- Lista de correções por compra, para o erro que é só de um arquivo antigo (`contato/correcao_das_partes.py` e `contato/partes_corrigidas_a_mao.json`): 25 documentos, com a página em que cada
  parte começa e acaba conferida a olho. Em 2 deles o arquivo publicado trata de outro objeto, e nenhuma parte é segura. A correção só vale para o arquivo que foi conferido. Lista mudada pede
  número novo da regra, e um teste cobra isso.
- Antes e depois na cópia da base de 24/12/2026 (682 compras da prefeitura): com termo seguro, 356 para 465, e as que só tinham a folha de rosto, 48 para 0. Com estudo seguro, 25 para 85. Com
  edital seguro, 438 para 447. Os 526 termos e os 97 estudos seguros da base inteira foram conferidos um a um por outro caminho, e todos começam e acabam na página certa.
- As partes ganham `vale` em `partes_do_documento_da_compra.buscar` e em `compras_para_escolher.modelo`: 17 compras têm mais de um termo seguro, e vale o último publicado que está inteiro.
- Operação nova na função do banco, `partes_do_documento_da_compra.refazer`: separa de novo, do texto guardado, os documentos separados por uma regra mais velha, um lote por chamada. O leitor da
  noite a chama antes da fila, então a regra nova chega sozinha ao que já estava separado. A separação antiga vai inteira para `parte_do_documento_da_compra_substituida`. O documento que dá erro fica com
  a separação que tinha e não para os outros.
- O leitor passa a baixar o termo e o estudo publicados com outro tipo ("Outros Documentos", ato que autoriza a contratação direta), pelo título (`contato/nome_do_arquivo_da_compra.py`). A
  mesma regra vale na busca fora de Contagem e na entrega do edital de fora, que passa a aceitar também o tipo projeto básico quando o pedido é o termo.
- Campo novo `sem_termo_antes_de` no disparo à mão do leitor da noite: pede de novo a lista de arquivos das compras sem termo seguro, uma vez cada. A hora que ainda não chegou é recusada.
- A marca de cortado (`truncado`) passa a valer também para o ZIP e o RAR com documentos que a leitura não abriu, e chega ao texto que parou no teto antes de a marca existir. A última parte do
  texto cortado fica duvidosa.
- Nenhuma migração, tabela ou recurso novo na nuvem. Mudam a função do banco, a imagem do leitor da noite e a função `carga-mapa-compras-edital-de-fora`.
- Testes: `tests/test_partes_do_documento_da_compra.py`, `tests/test_correcao_das_partes.py`, `tests/test_partes_no_banco.py`, `tests/test_compras_para_escolher.py`, `tests/test_nome_do_arquivo_da_compra.py`, `tests/test_documentos_da_compra.py`,
  `tests/test_documentos_diarios_na_nuvem.py`, `tests/test_leitor_da_noite.py` e `tests/test_disparo_manual_leitor_da_noite.py`.
