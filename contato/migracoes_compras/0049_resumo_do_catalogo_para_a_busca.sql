-- Migração do banco do piloto de compras (24/12/2026): o resumo do Catálogo Federal que a busca do Novo pedido lê.
-- Para que serve: achar o item de uma linha do pedido sem ler a tabela inteira do catálogo. Ela tem 224 MB, e a linha de palavras comuns
-- ("hierarquização de ações e obras") lia 13 mil blocos do disco. No ar, com 3 pessoas ao mesmo tempo, isso levou até 6,5 segundos.
-- Quem usa: contato/encaixe_no_catalogo.py. Como se prova: tests/test_encaixe_gabarito.py e tests/test_resumo_do_catalogo.py.
--
-- Entrada: item_do_catalogo_federal, que a carga semanal grava.
-- O que acontece:
-- 1- nome_do_item_no_catalogo guarda cada nome uma vez (uns 17 mil para 255 mil itens ativos), com as palavras dele.
-- 2- item_ativo_do_catalogo guarda só o código, o nome e o tamanho da descrição, uns 11 MB, na ordem do nome, e só dos itens ativos.
-- 3- O índice das palavras aponta para a tabela pequena. As palavras continuam só no catálogo, e a função abaixo as entrega ao índice.
-- 4- O gatilho refaz as linhas dos itens que a carga gravou, na mesma transação. A linha sai e entra de novo, porque o índice só relê as
--    palavras de linha nova.
-- Saída: as duas tabelas e o índice, uns 27 MB ao todo.
CREATE TABLE nome_do_item_no_catalogo (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nome TEXT NOT NULL,                          -- o PDM do material, ou as duas primeiras partes da descrição do serviço
    origem TEXT NOT NULL,                        -- o PDM ou a classe, de onde saem as palavras do nome (busca_do_nome do catálogo)
    busca TSVECTOR NOT NULL
);
CREATE UNIQUE INDEX nome_do_item_no_catalogo_unico ON nome_do_item_no_catalogo (md5(nome), md5(origem));

CREATE TABLE item_ativo_do_catalogo (
    servico BOOLEAN NOT NULL,                    -- falso: material
    codigo INTEGER NOT NULL,
    nome INTEGER NOT NULL REFERENCES nome_do_item_no_catalogo (id),
    tamanho INTEGER NOT NULL,                    -- letras da descrição, o desempate da busca
    PRIMARY KEY (servico, codigo)
);

-- Declarada imutável para o índice poder usá-la. O resultado só muda quando o catálogo muda, e aí o gatilho troca a linha e o índice a relê.
CREATE FUNCTION palavras_do_item_do_catalogo(e_servico BOOLEAN, o_codigo INTEGER) RETURNS TSVECTOR
LANGUAGE sql IMMUTABLE PARALLEL SAFE SET search_path FROM CURRENT AS $$
    SELECT strip(busca) FROM item_do_catalogo_federal WHERE tipo = CASE WHEN e_servico THEN 'servico' ELSE 'material' END AND codigo = o_codigo
$$;

CREATE FUNCTION resume_os_itens_do_catalogo() RETURNS TRIGGER
LANGUAGE plpgsql SECURITY DEFINER SET search_path FROM CURRENT AS $$
BEGIN
    DELETE FROM item_ativo_do_catalogo a USING mudados m WHERE a.servico = (m.tipo = 'servico') AND a.codigo = m.codigo;
    INSERT INTO nome_do_item_no_catalogo (nome, origem, busca)
    SELECT DISTINCT ON (n.nome, n.origem) n.nome, n.origem, m.busca_do_nome
    FROM mudados m CROSS JOIN LATERAL (SELECT
        CASE WHEN m.tipo = 'material' THEN coalesce(m.pdm_nome, split_part(m.descricao, ',', 1))
             ELSE split_part(m.descricao, ' - ', 1) || ' - ' || split_part(m.descricao, ' - ', 2) END AS nome,
        coalesce(m.pdm_nome, m.classe_nome, '') AS origem) n
    WHERE m.situacao = 'ativo' AND m.fora_do_arquivo_em IS NULL
    ORDER BY n.nome, n.origem
    ON CONFLICT (md5(nome), md5(origem)) DO NOTHING;
    INSERT INTO item_ativo_do_catalogo (servico, codigo, nome, tamanho)
    SELECT m.tipo = 'servico', m.codigo, n.id, length(m.descricao)
    FROM mudados m JOIN nome_do_item_no_catalogo n
      ON md5(n.nome) = md5(CASE WHEN m.tipo = 'material' THEN coalesce(m.pdm_nome, split_part(m.descricao, ',', 1))
                                ELSE split_part(m.descricao, ' - ', 1) || ' - ' || split_part(m.descricao, ' - ', 2) END)
     AND md5(n.origem) = md5(coalesce(m.pdm_nome, m.classe_nome, ''))
    WHERE m.situacao = 'ativo' AND m.fora_do_arquivo_em IS NULL
    ORDER BY n.nome, m.codigo;
    RETURN NULL;
END
$$;

CREATE TRIGGER resume_o_item_novo AFTER INSERT ON item_do_catalogo_federal
    REFERENCING NEW TABLE AS mudados FOR EACH STATEMENT EXECUTE FUNCTION resume_os_itens_do_catalogo();
CREATE TRIGGER resume_o_item_mudado AFTER UPDATE ON item_do_catalogo_federal
    REFERENCING NEW TABLE AS mudados FOR EACH STATEMENT EXECUTE FUNCTION resume_os_itens_do_catalogo();

-- O que o catálogo já tem, pela mesma conta do gatilho.
INSERT INTO nome_do_item_no_catalogo (nome, origem, busca)
SELECT DISTINCT ON (n.nome, n.origem) n.nome, n.origem, i.busca_do_nome
FROM item_do_catalogo_federal i CROSS JOIN LATERAL (SELECT
    CASE WHEN i.tipo = 'material' THEN coalesce(i.pdm_nome, split_part(i.descricao, ',', 1))
         ELSE split_part(i.descricao, ' - ', 1) || ' - ' || split_part(i.descricao, ' - ', 2) END AS nome,
    coalesce(i.pdm_nome, i.classe_nome, '') AS origem) n
WHERE i.situacao = 'ativo' AND i.fora_do_arquivo_em IS NULL
ORDER BY n.nome, n.origem;
INSERT INTO item_ativo_do_catalogo (servico, codigo, nome, tamanho)
SELECT i.tipo = 'servico', i.codigo, n.id, length(i.descricao)
FROM item_do_catalogo_federal i JOIN nome_do_item_no_catalogo n
  ON n.nome = CASE WHEN i.tipo = 'material' THEN coalesce(i.pdm_nome, split_part(i.descricao, ',', 1))
                   ELSE split_part(i.descricao, ' - ', 1) || ' - ' || split_part(i.descricao, ' - ', 2) END
 AND n.origem = coalesce(i.pdm_nome, i.classe_nome, '')
WHERE i.situacao = 'ativo' AND i.fora_do_arquivo_em IS NULL
ORDER BY n.nome, i.codigo;
CREATE INDEX item_ativo_do_catalogo_busca ON item_ativo_do_catalogo
    USING GIN (palavras_do_item_do_catalogo(servico, codigo)) WITH (fastupdate = off);
ANALYZE nome_do_item_no_catalogo;
ANALYZE item_ativo_do_catalogo;
