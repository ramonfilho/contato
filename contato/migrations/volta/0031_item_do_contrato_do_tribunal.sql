-- O caminho de volta da migração 0031 (20/12/2026): a tabela dos itens dos contratos do Tribunal sai, com os três índices dela.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations). Para voltar
-- atrás na nuvem, o texto daqui entra como a migração seguinte, numa PR que também tira de contato/tce_mg.py a leitura do
-- itemContrato. Apagar a tabela não perde informação: o arquivo do Tribunal tem o dado, e carregar de novo enche a tabela.
-- Nenhuma outra tabela depende dela (não há chave estrangeira).

DROP TABLE item_do_contrato_do_tribunal;
