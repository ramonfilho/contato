-- A pessoa troca a medida que a pesquisa de preços sugeriu para um item (27/12/2026).
-- Quem grava: contato/pesquisa_de_precos.py. `escolheu` leva no texto o nome da medida que ela apertou ("por quilo", "e-CNPJ em token"). Sem essa linha, vale a sugerida, que fica dentro dos preços achados.
ALTER TABLE acao_na_pesquisa_de_precos DROP CONSTRAINT acao_na_pesquisa_de_precos_acao_check;
ALTER TABLE acao_na_pesquisa_de_precos ADD CONSTRAINT acao_na_pesquisa_de_precos_acao_check CHECK (acao IN ('tirou', 'pos', 'justificou', 'cotou', 'desfez_a_cotacao', 'escolheu'));
ALTER TABLE acao_na_pesquisa_de_precos ADD CONSTRAINT a_escolha_diz_a_medida CHECK (acao <> 'escolheu' OR length(btrim(texto)) > 0);
