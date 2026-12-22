-- Migração do segundo dos três pacotes do catálogo das normas com versões por data (Decisão 104, 22/12/2026): uma linha por norma
-- guardada, com a situação da norma inteira.
-- NÚMERO: 0041, o próximo livre depois da 0040 (esfera e tipos das normas). O aplicador de migrações (db.listar_migracoes) recusa
-- salto na numeração, e nada no conteúdo depende do número.
--
-- Entrada: a norma_artigo (migrações 0016 e 0040), uma linha por artigo e por versão do artigo.
-- O que acontece: a tabela norma nasce preenchida com as normas que já estão guardadas. Cada artigo vale pelo estado da melhor
-- versão dele (vigente, depois a conferir, depois revogada, depois vetada, e por último substituída). A norma fica revogada quando
-- nenhum artigo dela está vigente nem a conferir e pelo menos um está revogado, revogada em parte quando tem artigo revogado e artigo
-- vigente ou a conferir, e vigente nos outros casos. revogada_por é a norma que revogou, quando a norma inteira está revogada e todos
-- os artigos revogados dizem a mesma. mudou_em é o dia da última carga que mudou alguma linha da norma (o maior carregado_em).
-- Depois disso, contato/normas_por_artigo.py refaz a linha de cada norma do lote na mesma transação da gravação, com a mesma regra
-- (o teste tests/test_catalogo_das_normas.py confere que as duas dão o mesmo resultado).
-- Saída: norma, chave (esfera, tipo, numero, ano). Nada é apagado: o usuário do piloto não tem DELETE.
CREATE TABLE norma (
    id BIGSERIAL PRIMARY KEY,
    esfera TEXT NOT NULL CHECK (esfera IN ('municipal', 'estadual', 'federal')),
    tipo TEXT NOT NULL CHECK (tipo IN ('lei', 'lei_complementar', 'decreto', 'decreto_lei')),
    numero INTEGER NOT NULL,
    ano INTEGER NOT NULL,
    artigos INTEGER NOT NULL,                    -- artigos distintos guardados
    versoes INTEGER NOT NULL,                    -- linhas da norma_artigo (todas as versões de todos os artigos)
    situacao TEXT NOT NULL CHECK (situacao IN ('vigente', 'revogada', 'revogada_em_parte')),
    revogada_por TEXT,
    mudou_em TEXT NOT NULL,                      -- AAAA-MM-DD da última carga que mudou alguma linha da norma
    CONSTRAINT norma_chave UNIQUE (esfera, tipo, numero, ano)
);
CREATE INDEX norma_situacao ON norma (situacao);

INSERT INTO norma (esfera, tipo, numero, ano, artigos, versoes, situacao, revogada_por, mudou_em)
SELECT esfera, tipo, numero, ano, count(*), sum(versoes),
       CASE WHEN bool_and(estado IN ('revogada', 'vetada')) AND bool_or(estado = 'revogada') THEN 'revogada'
            WHEN bool_or(estado = 'revogada') THEN 'revogada_em_parte' ELSE 'vigente' END,
       CASE WHEN bool_and(estado IN ('revogada', 'vetada')) AND bool_or(estado = 'revogada') AND count(DISTINCT revogada_por) = 1
            THEN min(revogada_por) END,
       max(mudou_em)
FROM (
    SELECT esfera, tipo, numero, ano, artigo, count(*) AS versoes, max(carregado_em) AS mudou_em,
           CASE WHEN bool_or(situacao = 'vigente') THEN 'vigente' WHEN bool_or(situacao = 'a_conferir') THEN 'a_conferir'
                WHEN bool_or(situacao = 'revogada') THEN 'revogada' WHEN bool_or(situacao = 'vetada') THEN 'vetada'
                ELSE 'substituida' END AS estado,
           max(por_norma) FILTER (WHERE situacao = 'revogada') AS revogada_por
    FROM norma_artigo
    GROUP BY esfera, tipo, numero, ano, artigo
) AS por_artigo
GROUP BY esfera, tipo, numero, ano;
