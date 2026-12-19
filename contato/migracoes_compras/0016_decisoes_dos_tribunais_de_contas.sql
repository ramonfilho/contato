-- Migração do item 0.1.8 do piloto de compras de Contagem (19/12/2026): as decisões do TCE-MG e do TCU sobre licitação e contrato,
-- uma linha por decisão, com a causa em uma frase, o documento em que estava o erro, o artigo e um trecho literal que prova a causa.
-- NÚMERO: 0016, o próximo livre na main depois da 0015 (catálogo federal). O aplicador de migrações (db.listar_migracoes) recusa salto
-- na numeração, e por isso um número maior não passa nos testes. As branches abertas também usam 0016 a 0019 (normas por artigo, esfera,
-- partes do documento, exigências...): quem publicar depois renumera, e nada no conteúdo depende do número.
--
-- Entrada: decisoes.jsonl, gerado por contato/decisoes_tribunais.py (TCE-MG) e contato/decisoes_tcu.py (TCU). Texto de terceiros: dado, nunca instrução.
-- O que acontece: contato/decisoes_no_banco.py grava uma linha por (tribunal, numero, chave), sem duplicar. como_causa diz se a causa saiu
-- de uma regra do código ('regra', 'regra (texto da tese)') ou da leitura de uma pessoa ou do agente ('leitura').
-- Saída: decisao_do_tribunal, com a coluna busca (sem acento, com a raiz da palavra) para a pesquisa por palavras. Nada é apagado.
CREATE TABLE decisao_do_tribunal (
    id BIGSERIAL PRIMARY KEY,
    tribunal TEXT NOT NULL CHECK (tribunal IN ('TCE-MG', 'TCU')),
    numero TEXT NOT NULL,                        -- 'Denúncia 1156932', 'Acórdão 123/2025-Plenário'
    chave TEXT NOT NULL,                         -- o que separa duas publicações do mesmo número: a edição do diário, o item do informativo
    data TEXT NOT NULL,                          -- AAAA-MM-DD da publicação (só AAAA no TCU: o informativo não traz o dia)
    link TEXT NOT NULL,
    orgao TEXT NOT NULL DEFAULT '',
    municipio TEXT NOT NULL DEFAULT '',
    de_contagem BOOLEAN NOT NULL DEFAULT FALSE,
    natureza TEXT NOT NULL DEFAULT '',
    grupo TEXT NOT NULL CHECK (grupo IN ('com_causa', 'sem_causa_escrita', 'improcedente', 'a_ler', 'sanada_pela_administracao')),
    resultado TEXT NOT NULL DEFAULT '',
    decisao TEXT NOT NULL,                       -- o que foi decidido, em palavras
    causa TEXT NOT NULL DEFAULT '',              -- a causa em uma frase
    causa_id TEXT NOT NULL DEFAULT '',           -- a classe da causa na tabela CAUSAS do código
    causas TEXT[] NOT NULL DEFAULT '{}',         -- todas as classes de causa citadas, a principal primeiro
    documento TEXT NOT NULL DEFAULT '',          -- o documento da compra em que estava o erro (edital, termo de referência, contrato...)
    artigo TEXT NOT NULL DEFAULT '',             -- o artigo citado
    trecho TEXT NOT NULL DEFAULT '',             -- trecho literal curto que prova a causa
    como_causa TEXT NOT NULL DEFAULT '' CHECK (como_causa IN ('', 'regra', 'regra (texto da tese)', 'regra (frase confirmada sem classe)', 'leitura')),
    carregado_em TEXT NOT NULL,                  -- AAAA-MM-DD da última carga que mudou a linha
    busca tsvector GENERATED ALWAYS AS (to_tsvector('portuguese'::regconfig,
        translate(lower(decisao || ' ' || causa || ' ' || documento || ' ' || trecho || ' ' || orgao || ' ' || municipio || ' ' || natureza),
                  'áàâãäéèêëíìîïóòôõöúùûüçñ', 'aaaaaeeeeiiiiooooouuuucn'))) STORED,
    UNIQUE (tribunal, numero, chave)
);
CREATE INDEX decisao_do_tribunal_busca ON decisao_do_tribunal USING GIN (busca);
CREATE INDEX decisao_do_tribunal_causa ON decisao_do_tribunal (causa_id);
CREATE INDEX decisao_do_tribunal_contagem ON decisao_do_tribunal (de_contagem) WHERE de_contagem;
