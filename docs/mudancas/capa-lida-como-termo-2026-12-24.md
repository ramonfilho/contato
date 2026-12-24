## Sem tag, 24/12/2026 (branch capa-lida-como-termo-2026-12-24)

- A separação do PDF do edital em partes passa à regra versão 4 (`contato/partes_do_documento_da_compra.py`). O redator só recebe parte segura, e a medida na base inteira achou erro nos dois
  sentidos: 48 compras em que a folha de rosto do anexo saía como termo seguro, 3 com a página errada e 146 em que o termo verdadeiro ficava duvidoso e nunca chegava a ele.
- O que muda na regra: a parte que é só a folha de rosto fica duvidosa. O título vale abaixo do timbre, no meio da página e na página que o PDF devolve numa linha só. O fim de uma frase
  ("conforme o Termo de Referência") e a lista de anexos não abrem parte. Os anexos do próprio termo contam à parte dos anexos do edital. O termo e o estudo duvidosos passam a seguros quando o
  texto trata de 7 dos assuntos do documento e a numeração começa do 1. A parte que começa no meio da página traz só o texto dela.
- Antes e depois na cópia da base de 24/12/2026 (682 compras da prefeitura): com termo seguro, 356 para 453, e as que só tinham a folha de rosto, 48 para 0. Com estudo seguro, 25 para 71. Com
  edital seguro, 438 para 446. Nenhum dos 308 termos certos perdeu página que fosse do termo.
- Operação nova na função do banco, `partes_do_documento_da_compra.refazer`: separa de novo, do texto guardado, os documentos separados por uma regra mais velha, um lote por chamada. O leitor da
  noite a chama antes da fila, então a regra nova chega sozinha ao que já estava separado. A separação antiga vai inteira para `parte_do_documento_da_compra_substituida`.
- O leitor passa a baixar o termo e o estudo publicados com outro tipo ("Outros Documentos", ato que autoriza a contratação direta), pelo título (`contato/nome_do_arquivo_da_compra.py`). A
  mesma regra vale na busca fora de Contagem e na entrega do edital de fora, que passa a aceitar também o tipo projeto básico quando o pedido é o termo.
- Campo novo `sem_termo_antes_de` no disparo à mão do leitor da noite: pede de novo a lista de arquivos das compras sem termo seguro, uma vez cada.
- A marca de cortado (`truncado`) passa a valer também para o ZIP e o RAR com documentos que a leitura não abriu, e chega ao texto que parou no teto antes de a marca existir. A última parte do
  texto cortado fica duvidosa.
- Nenhuma migração, tabela ou recurso novo na nuvem. Mudam a função do banco, a imagem do leitor da noite e a função `carga-mapa-compras-edital-de-fora`.
- Testes: `tests/test_partes_do_documento_da_compra.py`, `tests/test_partes_no_banco.py`, `tests/test_nome_do_arquivo_da_compra.py`, `tests/test_documentos_da_compra.py`,
  `tests/test_documentos_diarios_na_nuvem.py`, `tests/test_leitor_da_noite.py` e `tests/test_disparo_manual_leitor_da_noite.py`.
