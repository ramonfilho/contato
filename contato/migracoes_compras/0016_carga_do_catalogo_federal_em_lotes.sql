-- Migração 0016 do banco do piloto de compras de Contagem (19/12/2026): a carga do catálogo federal em lotes, para a Lambda semanal.
-- NÚMERO: 0016, o próximo livre na main depois da 0015 (catálogo federal, PR 187). As PRs abertas 186, 189, 190, 191 e 192 usam 0014, 0015,
-- 0018 e 0019 e vão renumerar quando a main chegar até elas.
--
-- Entrada: contato/catalogo_federal_em_lotes.py, chamado pela função do banco do piloto (30 s e pedidos de até uns 5 MB por chamada).
-- O que acontece: a carga que antes lia o arquivo inteiro de uma vez passa a ter três tempos: abrir (uma linha em carga_do_catalogo_federal
-- com estado aberta), gravar cada lote (uma linha em lote_da_carga_do_catalogo_federal, com os códigos que o lote trouxe) e fechar. Só o fechar
-- marca fora_do_arquivo_em, e só depois de conferir que o arquivo inteiro chegou. O lote guarda os códigos para o fechar saber quais itens
-- a fonte trouxe, sem regravar o item que não mudou (a carga semanal toca só o que mudou). Fechada a carga, os códigos do lote são apagados.
-- Saída: a coluna estado e as da versão da fonte na carga, a tabela de lotes e um índice que impede duas cargas abertas do mesmo tipo.
ALTER TABLE carga_do_catalogo_federal
    ADD COLUMN estado TEXT NOT NULL DEFAULT 'fechada' CHECK (estado IN ('aberta', 'fechada', 'abandonada')),
    ADD COLUMN fonte_etag TEXT,                  -- a impressão da versão do arquivo na fonte (ETag), para não baixar de novo o que já foi carregado
    ADD COLUMN fonte_modificada_em TEXT,         -- o Last-Modified da fonte, em AAAA-MM-DD HH:MM (UTC)
    ADD COLUMN fechada_em TEXT;
ALTER TABLE carga_do_catalogo_federal ALTER COLUMN sha256 DROP NOT NULL;            -- só se sabe depois de ler o arquivo inteiro
ALTER TABLE carga_do_catalogo_federal ALTER COLUMN linhas_no_arquivo SET DEFAULT 0;
ALTER TABLE carga_do_catalogo_federal ALTER COLUMN novos SET DEFAULT 0;
ALTER TABLE carga_do_catalogo_federal ALTER COLUMN alterados SET DEFAULT 0;
ALTER TABLE carga_do_catalogo_federal ALTER COLUMN sem_mudanca SET DEFAULT 0;
ALTER TABLE carga_do_catalogo_federal ALTER COLUMN fora_do_arquivo SET DEFAULT 0;
CREATE UNIQUE INDEX carga_do_catalogo_federal_uma_aberta ON carga_do_catalogo_federal (tipo) WHERE estado = 'aberta';

CREATE TABLE lote_da_carga_do_catalogo_federal (
    carga_id BIGINT NOT NULL REFERENCES carga_do_catalogo_federal (id),
    lote INTEGER NOT NULL CHECK (lote >= 1),
    linhas INTEGER NOT NULL,
    novos INTEGER NOT NULL,
    alterados INTEGER NOT NULL,
    sem_mudanca INTEGER NOT NULL,
    codigos INTEGER[],                           -- os códigos do lote, até o fechar da carga (depois fica vazio)
    gravado_em TEXT NOT NULL,
    PRIMARY KEY (carga_id, lote)
);
