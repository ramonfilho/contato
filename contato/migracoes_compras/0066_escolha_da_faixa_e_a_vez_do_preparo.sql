-- A pesquisa de preços pergunta o que o pedido não diz, e um item é preparado por uma chamada de cada vez (27/12/2026).
-- Quem grava: contato/pesquisa_de_precos.py. `escolheu` leva no texto a faixa que a pessoa escolheu ("por quilo", "e-CNPJ em token").
-- `preparando_ate` só vem na linha que reserva o item: enquanto a hora não passa, a segunda pessoa que abre a mesma compra não paga a mesma conferência. Quem lê os preços pula essas linhas.
ALTER TABLE acao_na_pesquisa_de_precos DROP CONSTRAINT acao_na_pesquisa_de_precos_acao_check;
ALTER TABLE acao_na_pesquisa_de_precos ADD CONSTRAINT acao_na_pesquisa_de_precos_acao_check CHECK (acao IN ('tirou', 'pos', 'justificou', 'cotou', 'desfez_a_cotacao', 'escolheu'));
ALTER TABLE acao_na_pesquisa_de_precos ADD CONSTRAINT a_escolha_diz_a_faixa CHECK (acao <> 'escolheu' OR length(btrim(texto)) > 0);
ALTER TABLE precos_achados_do_item ADD COLUMN preparando_ate TIMESTAMPTZ;
GRANT INSERT (preparando_ate) ON precos_achados_do_item TO compras_acesso;
