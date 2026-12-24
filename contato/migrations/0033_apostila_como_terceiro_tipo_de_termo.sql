-- 0033: a apostila entra como terceiro tipo de termo do contrato, ao lado do aditivo e da rescisão (23/12/2026).
--
-- A apostila é o registro simples, sem aditivo, que o órgão usa para o reajuste previsto no contrato e para o empenho.
-- Sem ela, a base não sabe a data do último reajuste de um contrato. Decisão 1090 do registro (18/12/2026).
--
-- O que muda: a regra da coluna tipo de termo_do_contrato passa a aceitar 'apostila', e a tabela ganha a coluna
-- descricao, o texto livre do termo, vazia em toda linha que já existe. A data da apostila vai em assinado_em, o tipo
-- dela (reajuste, empenho e os outros) em tipo_na_fonte, e o valor em valor, nas colunas que a tabela já tinha.
-- O que não muda: nenhuma linha é trocada nem apagada, e nenhuma tabela nasce. A regra entra como NOT VALID, que vale
-- para toda gravação nova e não relê a tabela: as linhas de hoje já passaram pela regra antiga, que é mais apertada.
-- Quem escreve: contato/termo_do_contrato.py, pela Lambda banco (operação termos_do_contrato.gravar).
-- O caminho de volta está em contato/migrations/volta/0033_apostila_como_terceiro_tipo_de_termo.sql.

ALTER TABLE termo_do_contrato DROP CONSTRAINT termo_do_contrato_tipo_check;
ALTER TABLE termo_do_contrato
  ADD CONSTRAINT termo_do_contrato_tipo_check CHECK (tipo IN ('aditivo', 'rescisao', 'apostila')) NOT VALID;
ALTER TABLE termo_do_contrato
  ADD COLUMN descricao TEXT;                     -- o texto livre do termo, como veio da fonte
