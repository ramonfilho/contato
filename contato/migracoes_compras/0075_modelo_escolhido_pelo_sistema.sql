-- Migração 0075 do banco do piloto de compras (31/12/2026): a escolha do modelo que o sistema fez sozinho.
-- NÚMERO: a 0073 e a 0074 são de outro pacote em construção (os preços). Esta não depende delas.
-- Para que serve: o histórico da compra diz se quem escolheu a compra que serve de modelo foi uma pessoa ou o sistema. As escolhas de antes foram todas de pessoa.
-- Quem grava: contato/compras_para_escolher.py. Quem lê: contato/compra_em_andamento.py.
ALTER TABLE escolha_da_compra_parecida ADD COLUMN pelo_sistema BOOLEAN NOT NULL DEFAULT false;
GRANT INSERT (pelo_sistema) ON escolha_da_compra_parecida TO compras_acesso;
