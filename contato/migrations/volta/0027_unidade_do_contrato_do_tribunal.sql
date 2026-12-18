-- O caminho de volta da migração 0027 (18/12/2026): as duas colunas da unidade saem da tabela do arquivo do Tribunal.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations). Para voltar
-- atrás na nuvem, o texto daqui entra como a migração seguinte, numa PR que também tira de contato/tce_mg.py a leitura
-- da unidade. Apagar as colunas não perde informação: o arquivo do Tribunal tem o dado, e carregar de novo enche as
-- colunas. A publicacao não muda, e as colunas unidade_codigo e unidade dela ficam como estão.

ALTER TABLE contrato_do_tribunal_de_contas_de_minas
  DROP COLUMN unidade,
  DROP COLUMN unidade_codigo;
