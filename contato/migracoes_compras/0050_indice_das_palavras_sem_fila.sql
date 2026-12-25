-- Migração do banco do piloto de compras (24/12/2026): o índice das palavras dos documentos deixa de ter fila de espera.
-- Para que serve: a busca das compras parecidas pergunta a este índice em quantos documentos cada palavra do pedido aparece (contato/base_de_leitura.py,
-- pesos_pelos_documentos). O documento novo entrava primeiro numa fila do índice, que só é arrumada na limpeza da tabela ou quando passa de 4 MB, e cada
-- palavra lia a fila inteira. Com a fila grande, o banco trocava o índice pela leitura da tabela toda. No ar, cada palavra do pedido custava uns 29 ms, e
-- um pedido de 16 palavras, 515 ms.
-- Como se prova: tests/test_base_de_leitura.py (test_o_indice_das_palavras_nao_guarda_documento_na_fila).
--
-- Entrada: o índice texto_do_documento_da_compra_busca (migração 0013).
-- O que acontece: a fila é desligada, e o que estava nela entra no índice. Cada documento novo passa a entrar direto.
-- Saída: o mesmo índice, com as mesmas respostas. Numa cópia do banco, a parte da busca que conta as palavras foi de 30 para 6 ms na mediana de 33 pedidos.
-- Os índices das normas, das decisões e do catálogo ficam como estão: nenhuma página espera por eles, e as cargas deles gravam muitas linhas de uma vez.
ALTER INDEX texto_do_documento_da_compra_busca SET (fastupdate = off);
SELECT gin_clean_pending_list('texto_do_documento_da_compra_busca');
