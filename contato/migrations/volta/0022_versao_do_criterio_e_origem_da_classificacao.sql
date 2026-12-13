-- Volta da migração 0022: tira de classificacao_do_contrato_potencial as colunas versao_do_criterio e origem.
-- As linhas ficam, sem a versão do critério e sem a origem. Rodar à mão, com o usuário dono, e apagar a linha 22 de
-- schema_version na mesma transação.

ALTER TABLE classificacao_do_contrato_potencial
  DROP COLUMN versao_do_criterio,
  DROP COLUMN origem;
