-- Migração 0066 do banco do piloto de compras (27/12/2026): a pessoa pode dar outro nome à compra.
-- NÚMERO: da 0058 à 0065 são de outros pacotes do mesmo lote. A 0063, da requisição (rascunho 443), faz esta mesma troca: se ela entrar antes ou junto, este arquivo sai.
-- Quem grava e lê: contato/compra_em_andamento.py e contato/nome_da_compra.py, sempre em nome de um usuário (contato/acesso_do_piloto.py).

-- Os campos da compra crescem a cada pacote. O nome de cada um mora no código (compra_em_andamento.TAMANHO_DOS_CAMPOS), que recusa o que não conhece, e o banco só confere a forma.
ALTER TABLE campo_da_compra DROP CONSTRAINT campo_da_compra_campo_check;
ALTER TABLE campo_da_compra ADD CONSTRAINT campo_da_compra_campo_check CHECK (campo ~ '^[a-z][a-z_]{2,59}$');
