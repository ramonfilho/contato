-- Migração 0032 do banco do piloto de compras de Contagem (19/12/2026): o modelo de documento de Contagem, com as seções na ordem, o
-- título que a prefeitura mais usa, em quantos documentos cada seção aparece, as frases fixas e os campos que mudam (item 5.3).
-- NÚMERO: provisório (20/12/2026). A main vai até a 0028, a 0029, a 0030 e a 0031 estão reservadas para pacotes em andamento, e
-- a fila renumera. Até lá contato.db.listar_migracoes recusa o salto, e é isso que segura a publicação.
--
-- Para que serve: a redação do termo de referência (item 5.1), e depois a do estudo técnico (3.1) e a do edital (8.1), escrevem no
-- formato que Contagem já usa.
-- Entrada: contato/dados/modelo_de_documento_de_contagem.json, que a função da migração grava a cada publicação
-- (contato/modelo_de_documento.py).
-- O que acontece: a carga grava o modelo e a seção novos, atualiza o que mudou e marca com a data o que saiu do arquivo. Nada é
-- apagado, porque o usuário do piloto não tem DELETE, e o que foi retirado fica com retirada_em preenchida.
-- Saída: modelo_de_documento (um por estrutura que a prefeitura usa, por tipo de documento) e secao_do_modelo_de_documento (as seções
-- de cada modelo, na ordem). A prefeitura é apontada pelo slug do cadastro, sem chave estrangeira, como na lista de exigências.
CREATE TABLE modelo_de_documento (
    chave TEXT PRIMARY KEY,                      -- prefeitura e modelo, como contagem/termo_saude
    prefeitura TEXT NOT NULL CHECK (prefeitura ~ '^[a-z][a-z0-9-]{1,59}$'),  -- o slug da tabela prefeitura
    modelo TEXT NOT NULL CHECK (modelo ~ '^[a-z][a-z0-9_]{2,79}$'),
    tipo TEXT NOT NULL CHECK (tipo IN ('termo_de_referencia', 'estudo_tecnico_preliminar', 'edital',
                                       'aviso_de_dispensa_eletronica', 'termo_de_ratificacao',
                                       'autorizacao_de_contratacao_direta')),
    nome TEXT NOT NULL,                          -- como a estrutura é chamada, em uma frase
    documentos INTEGER NOT NULL CHECK (documentos >= 2),  -- quantos documentos publicados seguem a estrutura
    conteudo JSONB NOT NULL,                     -- secretarias, modalidades, abertura, títulos raros e os documentos de origem
    versao TEXT NOT NULL,                        -- a versão do arquivo que gravou a linha
    gravada_em TEXT NOT NULL,
    atualizada_em TEXT NOT NULL,                 -- a última vez em que o conteúdo mudou
    retirada_em TEXT,                            -- quando o modelo saiu do arquivo. Vazia enquanto ele vale
    UNIQUE (prefeitura, modelo),
    CHECK (chave = prefeitura || '/' || modelo)
);
CREATE TABLE secao_do_modelo_de_documento (
    chave TEXT PRIMARY KEY,                      -- modelo e seção, como contagem/termo_saude/objeto
    modelo TEXT NOT NULL REFERENCES modelo_de_documento (chave),
    secao TEXT NOT NULL CHECK (secao ~ '^[a-z][a-z0-9_]{1,79}$'),
    ordem INTEGER NOT NULL CHECK (ordem >= 1),   -- a posição da seção no modelo
    titulo TEXT NOT NULL,                        -- o título que a prefeitura mais usa
    documentos INTEGER NOT NULL CHECK (documentos >= 1),  -- em quantos documentos da estrutura a seção aparece
    conteudo JSONB NOT NULL,                     -- títulos vistos, frases fixas com os campos, campos que mudam e a diferença
                                                 -- por secretaria ou modalidade
    gravada_em TEXT NOT NULL,
    atualizada_em TEXT NOT NULL,
    retirada_em TEXT,
    UNIQUE (modelo, secao),
    CHECK (chave = modelo || '/' || secao)
);
CREATE INDEX modelo_de_documento_tipo ON modelo_de_documento (prefeitura, tipo) WHERE retirada_em IS NULL;
CREATE INDEX secao_do_modelo_de_documento_ordem ON secao_do_modelo_de_documento (modelo, ordem) WHERE retirada_em IS NULL;
