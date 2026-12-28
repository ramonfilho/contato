-- A pessoa troca a medida que a pesquisa de preços sugeriu para um item (27/12/2026).
-- Quem grava: contato/pesquisa_de_precos.py. `escolheu` leva no texto o nome da medida que ela apertou ("por quilo", "e-CNPJ em token"). Sem essa linha, vale a sugerida, que fica dentro dos preços achados.
ALTER TABLE acao_na_pesquisa_de_precos DROP CONSTRAINT acao_na_pesquisa_de_precos_acao_check;
ALTER TABLE acao_na_pesquisa_de_precos ADD CONSTRAINT acao_na_pesquisa_de_precos_acao_check CHECK (acao IN ('tirou', 'pos', 'justificou', 'cotou', 'desfez_a_cotacao', 'escolheu'));
ALTER TABLE acao_na_pesquisa_de_precos ADD CONSTRAINT a_escolha_diz_a_medida CHECK (acao <> 'escolheu' OR length(btrim(texto)) > 0);
-- A conta com que a compra passou da etapa dos preços. Quem grava é contato/compra_em_andamento.py, no envio da etapa, com pesquisa_de_precos.CONTA. Vazio é a compra enviada antes desta migração, que
-- continua com o valor daquele dia: o arredondamento, a mesma empresa pelo nome e nenhuma compra barrada pela trava do valor absurdo.
ALTER TABLE andamento_da_compra ADD COLUMN conta_dos_precos SMALLINT CHECK (conta_dos_precos IS NULL OR (conta_dos_precos > 1 AND etapa = 'pesquisa-de-precos' AND acao = 'enviou'));
GRANT INSERT (conta_dos_precos) ON andamento_da_compra TO compras_acesso;
