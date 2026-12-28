-- Migração 0071 (28/12/2026, número provisório: a fila renumera na publicação): a procura direta nas obrigações da lei, por palavra e por sentido.
--
-- Para que serve: a obrigação só entrava na compra quando um dos 46 fatos abria a norma dela. A botina de segurança saiu sem a NR-6 porque nenhum fato dizia que a compra
-- é de equipamento de proteção. Com estas duas colunas, o texto da compra procura direto nas obrigações (contato/leis_procura.py), sem depender de fato.
-- palavras: os radicais do que a obrigação manda e de quando ela vale. O banco calcula sozinho.
-- sentido: 768 sinais, um para cada número do vetor do modelo intfloat/multilingual-e5-base menos a média das obrigações (1 quando passa da média). Ele vem do pacote, junto da
--   obrigação lida. Duas frases de mesmo sentido têm quase os mesmos sinais, e contar os diferentes nas 8.986 linhas leva milissegundos, sem extensão nova no banco.
-- Sem tabela nova: as duas colunas são da própria obrigação. Nenhuma linha existente muda de conteúdo.

ALTER TABLE obrigacao_da_lei
    ADD COLUMN palavras TSVECTOR GENERATED ALWAYS AS (to_tsvector('portuguese'::regconfig, normaliza_busca(obriga || ' ' || quando || ' ' || frase))) STORED,
    ADD COLUMN sentido BIT(768);

CREATE INDEX obrigacao_da_lei_pelas_palavras ON obrigacao_da_lei USING gin (palavras);

-- A leitura em que todo trecho foi recusado gravava zero obrigação, como se a lei não pedisse nada. Agora ela registra quantos trechos foram recusados, e a leitura anterior continua valendo.
ALTER TABLE leitura_do_artigo ADD COLUMN recusadas INTEGER NOT NULL DEFAULT 0 CHECK (recusadas >= 0);
