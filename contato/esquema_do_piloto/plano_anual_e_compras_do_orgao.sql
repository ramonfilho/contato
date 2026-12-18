-- O esquema do plano anual e das compras publicadas de um órgão, para o banco do piloto de compras (18/12/2026).
-- Este arquivo ainda não é uma migração: a pasta de migrações do piloto nasce no passo 2 (ligar o banco às funções),
-- e a primeira migração dela inclui o conteúdo deste arquivo. Até lá, os testes aplicam ele num esquema vazio.
-- O órgão é sempre uma coluna (cnpj_orgao), nunca uma tabela por cidade.

CREATE TABLE plano_anual_de_contratacoes (
    id_pca TEXT PRIMARY KEY,                  -- idPcaPncp, como 18715508000131-0-000001/2026
    cnpj_orgao TEXT NOT NULL,
    ano INTEGER NOT NULL,
    unidade_codigo TEXT,
    unidade TEXT,                             -- a unidade que publicou o plano, não a secretaria que pediu cada item
    publicado_em TEXT,
    atualizado_no_portal_em TEXT,             -- dataAtualizacaoGlobalPCA, a versão do plano no portal
    total_de_itens INTEGER NOT NULL,
    valor_total DOUBLE PRECISION NOT NULL,
    lido_em TEXT NOT NULL,
    conferido_em TEXT NOT NULL
);
CREATE INDEX plano_anual_de_contratacoes_orgao_ano ON plano_anual_de_contratacoes (cnpj_orgao, ano);

CREATE TABLE item_do_plano_anual (
    id_pca TEXT NOT NULL REFERENCES plano_anual_de_contratacoes (id_pca),
    numero_item INTEGER NOT NULL,
    cnpj_orgao TEXT NOT NULL,
    ano INTEGER NOT NULL,
    unidade_requisitante TEXT,                -- o nome que o portal traz, ou nulo quando o portal não preenche
    descricao TEXT,
    codigo_item TEXT,
    categoria TEXT,
    classe_codigo TEXT,
    classe_nome TEXT,
    grupo_contratacao TEXT,
    quantidade DOUBLE PRECISION,
    unidade_de_fornecimento TEXT,
    valor_unitario DOUBLE PRECISION,
    valor_total DOUBLE PRECISION,
    data_desejada TEXT,
    incluido_em TEXT,
    atualizado_no_portal_em TEXT,
    lido_em TEXT NOT NULL,
    retirado_em TEXT,                         -- preenchido quando uma leitura nova do mesmo plano não traz mais o item
    PRIMARY KEY (id_pca, numero_item)
);
CREATE INDEX item_do_plano_anual_orgao_ano ON item_do_plano_anual (cnpj_orgao, ano);

CREATE TABLE mudanca_do_plano_anual (
    id BIGSERIAL PRIMARY KEY,
    id_pca TEXT NOT NULL,
    numero_item INTEGER NOT NULL,
    tipo TEXT NOT NULL CHECK (tipo IN ('novo', 'alterado', 'retirado')),
    antes TEXT,                               -- o item antes, em JSON, nulo quando o item é novo
    depois TEXT,                              -- o item depois, em JSON, nulo quando o item foi retirado
    registrada_em TEXT NOT NULL
);
CREATE INDEX mudanca_do_plano_anual_plano ON mudanca_do_plano_anual (id_pca, numero_item);

CREATE TABLE compra_publicada_do_orgao (
    chave_origem TEXT PRIMARY KEY,            -- numeroControlePNCP
    cnpj_orgao TEXT NOT NULL,
    orgao TEXT,
    unidade_codigo TEXT,
    unidade TEXT,                             -- a unidade (secretaria) que o portal diz ter publicado a compra
    ano_da_compra INTEGER,
    numero_da_compra TEXT,
    processo TEXT,
    modalidade INTEGER,
    modalidade_nome TEXT,
    modo_disputa TEXT,
    amparo_legal TEXT,
    registro_preco INTEGER,
    objeto TEXT,
    valor_estimado DOUBLE PRECISION,
    valor_final DOUBLE PRECISION,
    situacao TEXT,
    cancelada INTEGER NOT NULL DEFAULT 0,
    publicada_em TEXT,
    atualizada_no_portal_em TEXT,
    link_do_portal TEXT,
    link_do_sistema_de_origem TEXT,
    lido_em TEXT NOT NULL,
    atualizado_em TEXT NOT NULL
);
CREATE INDEX compra_publicada_do_orgao_orgao_dia ON compra_publicada_do_orgao (cnpj_orgao, publicada_em);

CREATE TABLE leitura_do_portal_por_orgao (
    tipo TEXT NOT NULL CHECK (tipo IN ('plano', 'compra')),
    cnpj_orgao TEXT NOT NULL,
    ano INTEGER NOT NULL,
    recorte TEXT NOT NULL,                    -- a modalidade da compra, ou 'todos' no plano
    total_na_fonte INTEGER NOT NULL,          -- quantos registros o portal disse ter
    total_gravado INTEGER NOT NULL,           -- quantos o banco tem depois da gravação
    lido_em TEXT NOT NULL,
    PRIMARY KEY (tipo, cnpj_orgao, ano, recorte)
);

-- A ligação da linha do plano à compra publicada e ao contrato assinado (passo 13, 18/12/2026). Uma linha por linha do
-- plano e por compra ou contrato candidato. Sem chave estrangeira para o contrato, porque a cópia dos contratos no banco
-- do piloto (passo 8) ainda não existe. "duvida" é ligação que o programa não consegue afirmar, com o motivo no JSON.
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
