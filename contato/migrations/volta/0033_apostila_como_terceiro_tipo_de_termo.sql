-- O caminho de volta da migração 0033 (23/12/2026): a apostila sai de termo_do_contrato, com a coluna descricao.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations). Para voltar
-- atrás na nuvem, o texto daqui entra como a migração seguinte, numa PR que também tira de contato/tce_mg.py a leitura do
-- apostContrato.csv e de contato/termo_do_contrato.py o tipo apostila e o campo descricao.
--
-- As linhas de apostila são apagadas, porque a regra antiga não as aceita. O arquivo da fonte tem o dado, e carregar de
-- novo as grava. O aditivo, a rescisão e a publicacao não mudam, porque a apostila nunca escreve no contrato.

DELETE FROM termo_do_contrato WHERE tipo = 'apostila';
ALTER TABLE termo_do_contrato DROP COLUMN descricao;
ALTER TABLE termo_do_contrato DROP CONSTRAINT termo_do_contrato_tipo_check;
ALTER TABLE termo_do_contrato
  ADD CONSTRAINT termo_do_contrato_tipo_check CHECK (tipo IN ('aditivo', 'rescisao'));
