-- Migração 0013 do banco do piloto de compras de Contagem (18/12/2026): o estado "ata assinada", a tabela das atas e o registro da rodada
-- da noite (item 9 do sistema 1, pacotes 3b e 5). A 0009 é da PR 171 e a 0012 da PR 174: as duas precisam estar aplicadas antes.
--
-- 1- ligacao_do_plano_anual.tipo_alvo ganha "ata": a ata de registro de preços que traz a chave da compra leva as linhas da compra, como o
--    contrato (entrada 1101 do registro de decisões: a ata vira um estado próprio, "ata assinada").
-- 2- ata_do_cliente: uma linha por ata assinada e publicada, de qualquer fonte. Quem escreve é o leitor de atas (ainda não existe: nasce na pasta
--    de fontes da captação, entrada 1101). Até ele existir a tabela fica vazia, e o estado "ata assinada" só aparece quando uma ata entra aqui.
-- 3- rodada_da_noite: uma linha por dia e passo da cadeia noturna (a cópia dos contratos, as compras, os documentos, a ligação pela prova e os
--    candidatos). A cópia marca o dela, e a cadeia só liga depois de ver os três de leitura prontos. O papel da nuvem só tem SELECT, INSERT e
--    UPDATE, então o passo é regravado no mesmo dia por ON CONFLICT, sem DELETE.
ALTER TABLE ligacao_do_plano_anual DROP CONSTRAINT ligacao_do_plano_anual_tipo_alvo_check;
ALTER TABLE ligacao_do_plano_anual ADD CONSTRAINT ligacao_do_plano_anual_tipo_alvo_check
    CHECK (tipo_alvo IN ('compra', 'contrato', 'ata'));

CREATE TABLE ata_do_cliente (
    fonte TEXT NOT NULL CHECK (fonte ~ '^[a-z0-9_]+$'),
    chave_origem TEXT NOT NULL,
    cnpj_orgao TEXT,
    chave_da_compra TEXT,                     -- numeroControlePNCP da compra de onde a ata nasceu
    objeto TEXT,
    assinada_em TEXT,
    cancelada INTEGER NOT NULL DEFAULT 0 CHECK (cancelada IN (0, 1)),
    copiado_em TEXT NOT NULL,
    atualizado_em TEXT NOT NULL,
    PRIMARY KEY (fonte, chave_origem)
);
CREATE INDEX ata_do_cliente_chave_da_compra ON ata_do_cliente (chave_da_compra);

CREATE TABLE rodada_da_noite (
    dia TEXT NOT NULL CHECK (dia ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'),
    passo TEXT NOT NULL CHECK (passo IN ('copia', 'compras', 'documentos', 'ligacao_pela_prova', 'candidatos')),
    estado TEXT NOT NULL CHECK (estado IN ('completo', 'parcial', 'parou')),
    detalhe TEXT NOT NULL DEFAULT '{}',       -- JSON com as contagens do passo
    atualizada_em TEXT NOT NULL,
    PRIMARY KEY (dia, passo)
);
