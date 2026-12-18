-- Migração 0005 do banco do piloto de compras de Contagem (18/12/2026): a ligação da linha do plano anual à compra
-- publicada e ao contrato assinado (passo 13, contato/ligacao_do_plano.py). Uma linha por linha do plano e por compra ou
-- contrato candidato. Sem chave estrangeira para o contrato, porque o contrato mora na cópia noturna (migração 0006) e a
-- ligação pode apontar para um contrato de fonte que a cópia ainda não trouxe. "duvida" é ligação que o programa não
-- consegue afirmar, com o motivo no JSON.
CREATE TABLE ligacao_do_plano_anual (
    id_pca TEXT NOT NULL,
    numero_item INTEGER NOT NULL,
    tipo_alvo TEXT NOT NULL CHECK (tipo_alvo IN ('compra', 'contrato')),
    chave_alvo TEXT NOT NULL,                 -- numeroControlePNCP da compra, ou a chave do contrato na fonte dele
    fonte_do_alvo TEXT NOT NULL,              -- pncp (compra) ou tce_mg (contrato do Tribunal de Contas)
    situacao TEXT NOT NULL CHECK (situacao IN ('certa', 'duvida')),
    como TEXT NOT NULL CHECK (como IN ('identificador', 'comparacao', 'modelo')),
    pontos INTEGER NOT NULL,                  -- 0 a 4: secretaria, palavras, valor e data
    motivo TEXT NOT NULL,                     -- JSON: o que a comparação achou, e por que ficou em dúvida
    calculada_em TEXT NOT NULL,
    PRIMARY KEY (id_pca, numero_item, tipo_alvo, chave_alvo, fonte_do_alvo)
);
CREATE INDEX ligacao_do_plano_anual_alvo ON ligacao_do_plano_anual (tipo_alvo, fonte_do_alvo, chave_alvo);
