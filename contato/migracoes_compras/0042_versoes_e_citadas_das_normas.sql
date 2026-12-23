-- Migração do terceiro dos três pacotes do catálogo das normas com versões por data (Decisão 104, 22/12/2026), com o dia da
-- releitura de cada norma (Decisão 105, "Cento e cinco, reler tudo.") e as normas citadas e não guardadas (Decisão 106).
-- NÚMERO: 0042, o próximo livre depois da 0041 (catálogo das normas). O aplicador de migrações (db.listar_migracoes) recusa salto
-- na numeração, e nada no conteúdo depende do número.
--
-- Entrada: a norma_artigo (migrações 0016 e 0040) e a norma (migração 0041).
-- O que acontece:
--   1. norma_artigo_anterior guarda a linha de um artigo como estava antes de a gravação trocar o texto, a situação ou outro campo
--      dela. vista_desde é o carregado_em da linha trocada (o dia em que ela entrou na base daquele jeito) e substituida_em é o dia
--      da gravação que trocou. Até aqui o texto anterior era sobrescrito no banco e só ficava no disco do leitor.
--   2. norma.conferida_em é o dia da última releitura da norma no portal. A varredura mensal relê todas as normas guardadas que têm
--      link (Decisão 105) e grava o dia pela operação normas.releitura. A coluna nasce vazia e a primeira varredura depois da
--      publicação preenche. A Lei 14.133 continua vazia, porque não tem releitura automática.
--   3. norma_citada guarda cada norma citada no texto dos decretos guardados que não está na base, com quem cita e o dia da última
--      varredura que a achou (Decisão 106: as normas federais de passagem ficam como "citada, não guardada"). esfera vazia quer
--      dizer que a citação não diz a esfera, e ano 0 quer dizer que a citação não diz o ano.
-- Saída: norma_artigo_anterior, norma.conferida_em e norma_citada. Nada é apagado: o usuário do piloto não tem DELETE.
CREATE TABLE norma_artigo_anterior (
    id BIGSERIAL PRIMARY KEY,
    esfera TEXT NOT NULL,
    tipo TEXT NOT NULL,
    numero INTEGER NOT NULL,
    ano INTEGER NOT NULL,
    artigo TEXT NOT NULL,
    ordem INTEGER NOT NULL,
    texto TEXT NOT NULL,
    capitulo TEXT,
    secao TEXT,
    situacao TEXT NOT NULL,
    situacao_no_arquivo TEXT,
    por_norma TEXT,
    como_soube TEXT NOT NULL,
    arquivo_origem TEXT NOT NULL,
    vista_desde TEXT NOT NULL,                   -- AAAA-MM-DD: o carregado_em da linha que foi trocada
    substituida_em TEXT NOT NULL                 -- AAAA-MM-DD: o dia da gravação que trocou a linha
);
CREATE INDEX norma_artigo_anterior_artigo ON norma_artigo_anterior (esfera, tipo, numero, ano, artigo, ordem);

ALTER TABLE norma ADD COLUMN conferida_em TEXT;  -- AAAA-MM-DD da última releitura da norma no portal

CREATE TABLE norma_citada (
    id BIGSERIAL PRIMARY KEY,
    esfera TEXT NOT NULL CHECK (esfera IN ('municipal', 'estadual', 'federal', '')),
    tipo TEXT NOT NULL CHECK (tipo IN ('lei', 'lei_complementar', 'decreto', 'decreto_lei')),
    numero INTEGER NOT NULL,
    ano INTEGER NOT NULL DEFAULT 0,
    citada_em TEXT NOT NULL,                     -- quem cita, como "decreto 1838/2012 | decreto 200/2013"
    vista_em TEXT NOT NULL,                      -- AAAA-MM-DD da última varredura que achou a citação
    CONSTRAINT norma_citada_chave UNIQUE (esfera, tipo, numero, ano)
);
