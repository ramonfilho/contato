-- Migração 0016 do banco do piloto de compras de Contagem (19/12/2026): o catálogo federal de materiais (CATMAT) e de serviços (CATSER)
-- dentro do sistema (item 0.1.1 do passo 0, etapa 1).
-- NÚMERO: 0016 por ordem de quem coordena. As 0013, 0014 e 0015 estão reservadas a outras PRs e ainda não estão na main, então a numeração
-- da pasta só fecha (o db.listar_migracoes recusa salto) depois que as três entrarem.
--
-- Critério do Ramon, 19/12/2026 às 09:53:56: "começar pela lista do governo federal e manter como pendência na implementação do teste os
-- códigos do Sigma". Os códigos do Sigma (o sistema da prefeitura) não entram aqui.
-- Entrada: os arquivos materiais.csv e servicos.csv do catálogo federal (dados abertos do Compras.gov.br), lidos por contato/catalogo_federal.py.
-- O que acontece: item_do_catalogo_federal guarda uma linha por item, com a situação que a fonte dá (ativo ou inativo), chave (tipo, codigo)
-- porque o código de material e o de serviço são numerações separadas. A coluna busca é o texto da descrição sem acento e sem caixa, em
-- palavras do português, para achar "servico de limpeza" em "SERVIÇOS DE LIMPEZA". carga_do_catalogo_federal guarda uma linha por carga.
-- Saída: as duas tabelas. Nada é apagado: o item que a fonte deixa de trazer ganha fora_do_arquivo_em, e o usuário do piloto não tem DELETE.
CREATE TABLE item_do_catalogo_federal (
    tipo TEXT NOT NULL CHECK (tipo IN ('material', 'servico')),
    codigo INTEGER NOT NULL,                     -- o código CATMAT (material) ou CATSER (serviço)
    descricao TEXT NOT NULL,
    grupo_codigo INTEGER NOT NULL,
    grupo_nome TEXT NOT NULL,
    classe_codigo INTEGER,                       -- 704 dos 3.114 serviços não têm classe
    classe_nome TEXT,
    pdm_codigo INTEGER,                          -- padrão descritivo de material: só os materiais têm
    pdm_nome TEXT,
    situacao TEXT NOT NULL CHECK (situacao IN ('ativo', 'inativo')),
    incluido_em TEXT NOT NULL,                   -- AAAA-MM-DD da carga que trouxe o item
    fora_do_arquivo_em TEXT,                     -- AAAA-MM-DD da carga em que a fonte deixou de trazer o item (vazio enquanto ela traz)
    busca TSVECTOR GENERATED ALWAYS AS (
        to_tsvector('portuguese', translate(lower(descricao), 'áàâãäéèêëíìîïóòôõöúùûüçñ', 'aaaaaeeeeiiiiooooouuuucn'))
    ) STORED,
    PRIMARY KEY (tipo, codigo)
);
CREATE INDEX item_do_catalogo_federal_busca ON item_do_catalogo_federal USING GIN (busca);
CREATE INDEX item_do_catalogo_federal_codigo ON item_do_catalogo_federal (codigo);

CREATE TABLE carga_do_catalogo_federal (
    id BIGSERIAL PRIMARY KEY,
    tipo TEXT NOT NULL CHECK (tipo IN ('material', 'servico')),
    arquivo TEXT NOT NULL,                       -- o nome do arquivo lido
    sha256 TEXT NOT NULL,                        -- a impressão do arquivo, para saber se é o mesmo de outra carga
    linhas_no_arquivo INTEGER NOT NULL,
    novos INTEGER NOT NULL,
    alterados INTEGER NOT NULL,
    sem_mudanca INTEGER NOT NULL,
    fora_do_arquivo INTEGER NOT NULL,            -- itens que a fonte não trouxe nesta carga e ainda não estavam marcados
    feita_em TEXT NOT NULL                       -- AAAA-MM-DD
);
