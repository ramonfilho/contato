-- Migração 0021 do banco do piloto de compras de Contagem (19/12/2026): o registro de cada conferência do catálogo federal.
-- NÚMERO: 0021, o próximo livre na main depois da 0020 (exigências da requisição, do aviso e das atas, PR 192).
--
-- Entrada: a função carga-mapa-compras-catalogo avisa, no fim da rotina de cada catálogo, quando conferiu, de onde veio o disparo
-- (relogio: o evento da agenda semanal, com origem "relogio" no corpo. manual: qualquer outra chamada) e como terminou.
-- O que acontece: uma linha por conferência e por tipo, inclusive a que só viu o mesmo ETag e saiu sem baixar (ja_carregada), que a
-- tabela carga_do_catalogo_federal não registra. Sem isso, conferir o disparo automático de domingo exigia ler o CloudWatch.
-- Saída: a operação catalogo.estado passa a mostrar a última conferência de cada tipo.
CREATE TABLE conferencia_do_catalogo_federal (
    id BIGSERIAL PRIMARY KEY,
    tipo TEXT NOT NULL CHECK (tipo IN ('material', 'servico')),
    conferida_em TEXT NOT NULL,                  -- AAAA-MM-DD HH:MM:SS em UTC
    origem TEXT NOT NULL CHECK (origem IN ('relogio', 'manual')),
    situacao TEXT NOT NULL CHECK (situacao IN ('carregada', 'ja_carregada', 'parcial', 'falhou'))
);
CREATE INDEX conferencia_do_catalogo_federal_tipo ON conferencia_do_catalogo_federal (tipo, id DESC);

-- A busca ponderada pelo nome do item (19/12/2026): o nome do item (o PDM do material, ou a classe do serviço, que não tem PDM) vira uma coluna
-- própria, sem acento e em palavras do português, como a busca. Sem ela a consulta teria de montar o texto do nome de cada item achado, e
-- "toner" (uns 20 mil itens) passava de 60 ms. Gerada, então a carga em lotes não precisa saber dela. Esta migração reescreve a tabela uma vez
-- (uns 350 mil itens).
ALTER TABLE item_do_catalogo_federal ADD COLUMN busca_do_nome TSVECTOR GENERATED ALWAYS AS (
    to_tsvector('portuguese', translate(lower(coalesce(pdm_nome, classe_nome, '')), 'áàâãäéèêëíìîïóòôõöúùûüçñ', 'aaaaaeeeeiiiiooooouuuucn'))
) STORED;
