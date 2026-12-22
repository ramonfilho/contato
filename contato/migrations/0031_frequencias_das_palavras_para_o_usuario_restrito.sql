-- Migração 0031 (21/12/2026, renumerada de 0030 na publicação de 22/12/2026): a raridade das palavras do objeto, que a ANALYZE guarda para o índice da 0028, passa a ser lida
-- também pelo usuário restrito da função do banco, por uma função que roda com os direitos do dono.
--
-- O problema medido no ar em 21/12/2026: a busca de compra parecida (contato/compra_parecida_na_captacao.py, _frequencias) lia as
--   1.000 palavras mais frequentes do índice idx_publicacao_palavras_do_objeto na visão pg_stats. A pg_stats só mostra a estatística de
--   índice a quem é dono dele, porque índice não tem permissão própria e o Postgres confere a do dono. No ar o dono é o usuário que
--   aplica as migrações, e a busca roda com o usuário restrito: ele recebia zero linhas, a busca achava que o índice estava sem
--   estatística e contava cada palavra do pedido pela publicacao inteira. Só a contagem de "limpez" passou de 10 s, e as buscas caíam
--   no teto de 8 s. Nos testes a busca rodava com o dono, e a estatística aparecia.
-- O que muda: a função palavras_comuns_do_objeto() devolve as mesmas duas listas (as palavras e a fração de linhas que tem cada uma)
--   e roda com os direitos do dono (SECURITY DEFINER). Ela só lê a estatística desse índice, e o search_path fica preso no esquema da
--   migração, como na função dos gatilhos da 0029. A função fica aberta a todo usuário do banco (o padrão do Postgres para função),
--   porque a lista é de palavras de objeto de compra pública, sem nenhum dado pessoal.
-- Sem estatística (índice recém-criado e sem ANALYZE), a função devolve as duas listas vazias, e a busca conta as palavras como antes.

CREATE OR REPLACE FUNCTION palavras_comuns_do_objeto(OUT palavras TEXT[], OUT fracoes REAL[])
LANGUAGE sql STABLE SECURITY DEFINER AS $$
  SELECT coalesce((SELECT s.most_common_elems::text::text[] FROM pg_catalog.pg_stats s
                   WHERE s.schemaname = current_schema() AND s.tablename = 'idx_publicacao_palavras_do_objeto' LIMIT 1), '{}'),
         coalesce((SELECT s.most_common_elem_freqs FROM pg_catalog.pg_stats s
                   WHERE s.schemaname = current_schema() AND s.tablename = 'idx_publicacao_palavras_do_objeto' LIMIT 1), '{}')
$$;

DO $$ BEGIN
  EXECUTE format('ALTER FUNCTION palavras_comuns_do_objeto() SET search_path = %I, pg_temp', current_schema());
END $$;
