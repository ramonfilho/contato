-- Migração do banco do piloto de compras (26/12/2026): a busca geral, a caixa no alto de toda tela, passa a ler palavras já prontas.
-- Para que serve: nenhuma busca passar de 3 segundos. Em 26/12/2026, no ar, 6 de 16 passaram, e "Secretaria de Saúde" levou até 11.
-- Quem usa: contato/busca_do_piloto.py. Como se prova: tests/test_busca_geral_rapida.py.
--
-- As duas causas que ela tira:
-- 1- Processador. Cada busca refazia as palavras de cada título (tirar o acento, seis trocas de plural, o dicionário e a semelhança), linha por linha, em
--    uns 3.800 contratos, compras e itens do plano. Agora elas ficam guardadas na própria linha, em coluna gerada: o banco as refaz quando o título muda.
-- 2- Disco. Para pôr em ordem os documentos achados, a busca lia a lista inteira de palavras de cada um, até 11.528 páginas de 8 KB numa busca só, e o
--    banco tem 90 MB livres para guardá-las na memória. Agora cada lista está repartida em 128 baldes, pelo começo do md5 da palavra, e a busca lê só os
--    baldes das palavras digitadas.
--
-- A ordem dos passos é a que segura menos as tabelas: a repartição, que demora, não impede ninguém de ler, e as colunas novas ficam para o fim.

-- O título sem acento e em minúscula: a mesma conta de _plano, em contato/busca_do_piloto.py.
CREATE FUNCTION texto_para_a_busca(t TEXT) RETURNS TEXT LANGUAGE sql IMMUTABLE PARALLEL SAFE
RETURN lower(translate(coalesce(t, ''), 'ÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇáàâãäéèêëíìîïóòôõöúùûüç', 'aaaaaeeeeiiiiooooouuuucaaaaaeeeeiiiiooooouuuuc'));

CREATE FUNCTION palavras_para_a_busca(t TEXT) RETURNS TSVECTOR LANGUAGE sql IMMUTABLE PARALLEL SAFE
RETURN to_tsvector('portuguese'::regconfig, normaliza_busca(coalesce(t, '')));

CREATE FUNCTION balde_da_palavra(palavra TEXT) RETURNS SMALLINT LANGUAGE sql IMMUTABLE PARALLEL SAFE
RETURN (('x' || left(md5(palavra), 2))::bit(8)::integer % 128)::smallint;

-- A lista de palavras de um documento, com o lugar de cada uma, repartida nos 128 baldes. O balde vazio também sai, para a releitura do documento trocar todos.
CREATE FUNCTION palavras_em_baldes(lista TSVECTOR) RETURNS TABLE (balde SMALLINT, posicoes INTEGER, palavras TSVECTOR)
LANGUAGE sql IMMUTABLE PARALLEL SAFE SET search_path FROM CURRENT AS $$
    WITH u AS MATERIALIZED (SELECT lexeme, positions, balde_da_palavra(lexeme) AS balde FROM unnest(lista)),
    b AS (SELECT u.balde, string_agg('''' || replace(replace(u.lexeme, '\', '\\'), '''', '''''') || ''':' || array_to_string(u.positions, ','), ' ') AS texto
          FROM u GROUP BY u.balde)
    SELECT n::smallint, (SELECT coalesce(sum(cardinality(u.positions)), 0) FROM u)::integer, coalesce(b.texto, '')::tsvector
    FROM generate_series(0, 127) AS n LEFT JOIN b ON b.balde = n
$$;

CREATE TABLE palavras_do_documento_por_balde (
    chave_compra TEXT NOT NULL,
    sequencial_documento INTEGER NOT NULL,
    balde SMALLINT NOT NULL,
    posicoes INTEGER NOT NULL,                 -- quantas palavras o documento inteiro tem, o divisor da nota (ts_rank com a norma 1)
    palavras TSVECTOR NOT NULL,
    FOREIGN KEY (chave_compra, sequencial_documento) REFERENCES texto_do_documento_da_compra (chave_compra, sequencial_documento) ON DELETE CASCADE
) WITH (fillfactor = 75);   -- o espaço que sobra em cada página recebe o documento relido, e o balde continua junto no disco
CREATE FUNCTION reparte_as_palavras_do_documento() RETURNS TRIGGER LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
BEGIN
    INSERT INTO palavras_do_documento_por_balde (chave_compra, sequencial_documento, balde, posicoes, palavras)
    SELECT NEW.chave_compra, NEW.sequencial_documento, b.balde, b.posicoes, b.palavras FROM palavras_em_baldes(NEW.busca) b
    ON CONFLICT (chave_compra, sequencial_documento, balde) DO UPDATE SET posicoes = EXCLUDED.posicoes, palavras = EXCLUDED.palavras;
    RETURN NULL;
END
$$;
CREATE TRIGGER reparte_as_palavras AFTER INSERT OR UPDATE OF texto ON texto_do_documento_da_compra
    FOR EACH ROW EXECUTE FUNCTION reparte_as_palavras_do_documento();

INSERT INTO palavras_do_documento_por_balde (chave_compra, sequencial_documento, balde, posicoes, palavras)
SELECT t.chave_compra, t.sequencial_documento, b.balde, b.posicoes, b.palavras
FROM texto_do_documento_da_compra t CROSS JOIN LATERAL palavras_em_baldes(t.busca) b
ORDER BY b.balde, t.chave_compra, t.sequencial_documento;   -- cada balde fica junto no disco
ALTER TABLE palavras_do_documento_por_balde ADD PRIMARY KEY (chave_compra, sequencial_documento, balde);
CREATE INDEX palavras_do_documento_por_balde_balde ON palavras_do_documento_por_balde (balde);
ANALYZE palavras_do_documento_por_balde;

-- A busca passa a perguntar também ao índice das palavras como foram escritas, e ele deixa de ter fila, como o outro (migração 0050).
SELECT gin_clean_pending_list('texto_do_documento_da_compra_palavras');
ALTER INDEX texto_do_documento_da_compra_palavras SET (fastupdate = off);

-- As colunas de cada título. A ordem dos campos é a de CAMPOS, em contato/busca_do_piloto.py. A tabela é regravada, e ninguém a lê até o fim da migração.
-- O toast_tuple_target deixa a linha de até 8 KB inteira na tabela. Sem ele, o objeto comprido iria para fora dela, e cada um seria um pedido a mais ao disco.
ALTER TABLE contrato_do_cliente SET (toast_tuple_target = 8160);
ALTER TABLE compra_publicada_do_orgao SET (toast_tuple_target = 8160);
ALTER TABLE secretaria_do_item_do_plano
    ADD COLUMN textos_da_busca TEXT[] NOT NULL GENERATED ALWAYS AS (ARRAY[texto_para_a_busca(nome_lido)]) STORED,
    ADD COLUMN palavras_da_busca TSVECTOR[] NOT NULL GENERATED ALWAYS AS (ARRAY[palavras_para_a_busca(nome_lido)]) STORED;
ALTER TABLE item_do_plano_anual
    ADD COLUMN textos_da_busca TEXT[] NOT NULL GENERATED ALWAYS AS (ARRAY[texto_para_a_busca(descricao), texto_para_a_busca(categoria), texto_para_a_busca(classe_nome), texto_para_a_busca(id_pca)]) STORED,
    ADD COLUMN palavras_da_busca TSVECTOR[] NOT NULL GENERATED ALWAYS AS (ARRAY[palavras_para_a_busca(descricao), palavras_para_a_busca(categoria), palavras_para_a_busca(classe_nome)]) STORED;
ALTER TABLE contrato_do_cliente
    ADD COLUMN textos_da_busca TEXT[] NOT NULL GENERATED ALWAYS AS (ARRAY[texto_para_a_busca(objeto), texto_para_a_busca(fornecedor), texto_para_a_busca(secretaria), texto_para_a_busca(chave_origem)]) STORED,
    ADD COLUMN palavras_da_busca TSVECTOR[] NOT NULL GENERATED ALWAYS AS (ARRAY[palavras_para_a_busca(objeto), palavras_para_a_busca(fornecedor), palavras_para_a_busca(secretaria)]) STORED;
ALTER TABLE compra_publicada_do_orgao
    ADD COLUMN textos_da_busca TEXT[] NOT NULL GENERATED ALWAYS AS (ARRAY[texto_para_a_busca(objeto), texto_para_a_busca(unidade), texto_para_a_busca(numero_da_compra),
        texto_para_a_busca(numero_da_compra || '/' || ano_da_compra::text), texto_para_a_busca(processo), texto_para_a_busca(chave_origem)]) STORED,
    ADD COLUMN palavras_da_busca TSVECTOR[] NOT NULL GENERATED ALWAYS AS (ARRAY[palavras_para_a_busca(objeto), palavras_para_a_busca(unidade)]) STORED;

-- O objeto parecido com o que a pessoa digitou errado: a conta da semelhança em cada objeto era o que sobrava de mais demorado.
CREATE INDEX contrato_do_cliente_objeto_parecido ON contrato_do_cliente USING gin ((textos_da_busca[1]) public.gin_trgm_ops);
CREATE INDEX compra_publicada_do_orgao_objeto_parecido ON compra_publicada_do_orgao USING gin ((textos_da_busca[1]) public.gin_trgm_ops);
