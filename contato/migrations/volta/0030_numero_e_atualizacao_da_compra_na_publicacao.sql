-- O caminho de volta da migração 0030 (20/12/2026): as duas colunas da compra saem da publicacao.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations). Para voltar
-- atrás na nuvem, o texto daqui entra como a migração seguinte, numa PR que também tira de carga_mapa/publicacao.py a
-- gravação das duas colunas. Apagar as colunas não perde informação que não volte: o portal tem o número e a hora, e a
-- releitura enche as colunas de novo. O piloto de compras guarda as suas cópias, então a busca por número segue.

ALTER TABLE publicacao
  DROP COLUMN numero_da_compra,
  DROP COLUMN atualizada_no_portal_em;
