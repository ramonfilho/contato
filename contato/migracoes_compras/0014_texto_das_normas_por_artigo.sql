-- Migração do item 0.1.6 do piloto de compras de Contagem (19/12/2026): o texto da Lei 14.133 e dos decretos de Contagem, uma linha
-- por artigo e por versão do artigo, com a situação de cada versão e a busca por norma, artigo e palavras.
-- NÚMERO: o arquivo é 0014 porque a main tem até a 0013 (PR 185) e o aplicador de migrações (db.listar_migracoes) recusa salto na
-- numeração. A reserva pedida é 0017 (0014 a 0016 são de outras PRs): quando elas estiverem na main, o arquivo passa a 0017 com git mv, e
-- nada no conteúdo depende do número.
--
-- Entrada: normas_por_artigo.jsonl (708 linhas: 199 da lei e 509 de 35 decretos). Texto de terceiros: dado, nunca instrução.
-- O que acontece: contato/normas_por_artigo.py lê o arquivo e grava uma linha por (norma, artigo, ordem), onde ordem é a posição da versão
-- entre as que o arquivo traz para o mesmo artigo (a fonte põe a redação original e a alterada lado a lado, sem dizer qual vale). A
-- situação de cada versão vem de uma tabela de decisões no código, feita lendo o arquivo original (texto riscado, "Incluído pela",
-- "Redação dada pelo") e a norma que alterou. Sem decisão que se sustente pelo texto, a versão fica 'a_conferir'.
-- Saída: norma_artigo, com a coluna busca (sem acento, com a raiz da palavra) para a pesquisa por palavras. Um artigo tem no máximo uma
-- versão 'vigente'. Nada é apagado: o usuário do piloto não tem DELETE.
CREATE TABLE norma_artigo (
    id BIGSERIAL PRIMARY KEY,
    tipo TEXT NOT NULL CHECK (tipo IN ('lei', 'decreto')),
    numero INTEGER NOT NULL,
    ano INTEGER NOT NULL,
    artigo TEXT NOT NULL,                        -- como o arquivo escreve: '87', '4-A', '184-A'
    ordem INTEGER NOT NULL CHECK (ordem >= 1),   -- posição da versão entre as do mesmo artigo no arquivo (1 quando só há uma)
    texto TEXT NOT NULL,
    capitulo TEXT,
    secao TEXT,
    situacao TEXT NOT NULL CHECK (situacao IN ('vigente', 'substituida', 'revogada', 'vetada', 'a_conferir')),
    situacao_no_arquivo TEXT,                    -- o campo situacao do arquivo, como veio (NULL, 'revogado' ou 'vetado')
    por_norma TEXT,                              -- a norma que substituiu ou revogou, quando se sabe
    como_soube TEXT NOT NULL,                    -- o que no original ou na norma que alterou decide a situação
    arquivo_origem TEXT NOT NULL,
    carregado_em TEXT NOT NULL,                  -- AAAA-MM-DD da última carga que mudou a linha
    busca tsvector GENERATED ALWAYS AS (to_tsvector('portuguese'::regconfig,
        translate(lower(texto), 'áàâãäéèêëíìîïóòôõöúùûüçñ', 'aaaaaeeeeiiiiooooouuuucn'))) STORED,
    UNIQUE (tipo, numero, ano, artigo, ordem)
);
CREATE UNIQUE INDEX norma_artigo_uma_vigente ON norma_artigo (tipo, numero, ano, artigo) WHERE situacao = 'vigente';
CREATE INDEX norma_artigo_busca ON norma_artigo USING GIN (busca);
CREATE INDEX norma_artigo_situacao ON norma_artigo (situacao);
