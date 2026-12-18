-- Migração 0012 do banco do piloto de compras de Contagem (18/12/2026): o passo "atas" na rodada da noite (item 9 do sistema 1, leitor de atas).
-- A 0011 (PR 177) precisa estar aplicada antes: ela criou ata_do_cliente e rodada_da_noite.
--
-- O leitor de atas (contato/fontes/atas_pncp.py) passa a rodar na cadeia da noite entre as compras e os documentos, e marca o passo dele em
-- rodada_da_noite. A trava da coluna passo só aceitava os cinco passos da 0011, então ela é refeita com seis. A tabela ata_do_cliente não muda.
ALTER TABLE rodada_da_noite DROP CONSTRAINT rodada_da_noite_passo_check;
ALTER TABLE rodada_da_noite ADD CONSTRAINT rodada_da_noite_passo_check
    CHECK (passo IN ('copia', 'compras', 'atas', 'documentos', 'ligacao_pela_prova', 'candidatos'));
