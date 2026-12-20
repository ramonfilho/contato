-- O caminho de volta da migração 0032 (20/12/2026): a tabela item_homologado_do_pncp e os três índices dela saem.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations). Para voltar
-- atrás na nuvem, o texto daqui entra como a migração seguinte, numa PR que também tira o leitor
-- contato/itens_homologados_do_pncp.py. Apagar a tabela não perde informação que não volte: a API de dados abertos guarda
-- os resultados, e carregar o dia de novo enche a tabela. Nenhuma outra tabela aponta para ela.

DROP TABLE item_homologado_do_pncp;
