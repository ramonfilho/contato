-- Migração 0030 (19/12/2026, nasceu como 0029 provisória): a tabela das exigências passa a aceitar as que vêm de decisões dos tribunais de contas.
--
-- Hoje a coluna norma só aceita 'lei' e 'decreto'. Esta migração abre 'decisao_tce_mg' e 'decisao_tcu' e cria duas colunas:
-- link (o endereço da decisão) e tribunal ('TCE-MG' ou 'TCU'). Nenhuma linha existente muda: as 444 da lei e dos decretos
-- ficam com link e tribunal vazios. Um CHECK amarra a origem: linha de lei ou decreto não tem tribunal nem link, e linha de
-- decisão tem os dois, com o tribunal certo para a norma.
ALTER TABLE exigencia_do_documento_da_compra DROP CONSTRAINT exigencia_do_documento_da_compra_norma_check;
ALTER TABLE exigencia_do_documento_da_compra ADD CONSTRAINT exigencia_do_documento_da_compra_norma_check
  CHECK (norma IN ('lei', 'decreto', 'decisao_tce_mg', 'decisao_tcu'));
ALTER TABLE exigencia_do_documento_da_compra ADD COLUMN link TEXT;
ALTER TABLE exigencia_do_documento_da_compra ADD COLUMN tribunal TEXT CHECK (tribunal IN ('TCE-MG', 'TCU'));
ALTER TABLE exigencia_do_documento_da_compra ADD CONSTRAINT exigencia_do_documento_da_compra_origem_check CHECK (
  (norma IN ('lei', 'decreto') AND tribunal IS NULL AND link IS NULL)
  OR (norma = 'decisao_tce_mg' AND tribunal IS NOT NULL AND tribunal = 'TCE-MG' AND link IS NOT NULL)
  OR (norma = 'decisao_tcu' AND tribunal IS NOT NULL AND tribunal = 'TCU' AND link IS NOT NULL));
