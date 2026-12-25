-- Migração do banco do piloto de compras (24/12/2026): o processo guarda quem o abriu, e a limpeza de teste apaga o que usuário de teste abriu.
-- Para que serve: a prova no ar poder abrir um pedido de verdade e remover tudo depois. Ramon, 22/12/2026, 11:11:05: "pra mim não tem importância deixar
-- dado de teste no banco, desde que seja removido depois." O pedido nasce com a referência PED-, e a limpeza (migrações 0037 e 0044) só conhecia TESTE-.
-- Quem usa: a operação dado_de_teste.apagar. Como se prova: tests/test_dado_de_teste.py.
--
-- 1- processo.aberto_por é preenchido pelo banco, com o usuário da transação (app.usuario_id). O papel compras_acesso não tem permissão de escrever nele,
--    então quem abre não consegue dizer que foi outro. O processo de antes desta migração fica vazio, e vazio nunca conta como de teste.
-- 2- O que sai: o processo aberto por usuário de teste (e-mail @teste.invalid), com qualquer referência, e o TESTE- de antes desta migração. Com ele sai o
--    que pende dele, em toda tabela que aponta para processo: a lista vem do catálogo do Postgres, e tabela nova já nasce coberta.
-- 3- O que nunca sai: o processo aberto por usuário de verdade, mesmo com TESTE- na referência, e o que usuário de verdade gravou em qualquer processo.
--    Se usuário de verdade e usuário de teste estão no mesmo processo, aberto por qualquer um dos dois, a função para, não apaga nada e diz qual é o
--    processo, em que tabela e quem mexeu (o número do usuário, porque a resposta também vai ao registro da função, que não guarda e-mail de ninguém).
-- 4- Quem chama segura a trava das gravações (db.escrever, em compras_banco.py): nada é gravado entre a conferência e o apagamento.
-- A tabela que aponta para uma dessas filhas, e não para processo, faz o banco recusar a limpeza inteira, sem apagar pela metade.
ALTER TABLE processo ADD COLUMN aberto_por INTEGER DEFAULT compras_variavel('app.usuario_id')::integer REFERENCES usuario (id);

DO $$
BEGIN
  EXECUTE format($f$
    CREATE OR REPLACE FUNCTION apagar_dado_de_teste() RETURNS JSONB
      LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, %I AS $c$
    DECLARE
      n JSONB := '{}'::jsonb;
      c INTEGER;
      saem INTEGER[];
      presos TEXT;
      ligados TEXT[] := '{}';
      t RECORD;
    BEGIN
      saem := ARRAY(SELECT p.id FROM processo p LEFT JOIN usuario u ON u.id = p.aberto_por
                    WHERE u.email LIKE '%%@teste.invalid' OR (p.aberto_por IS NULL AND p.referencia LIKE 'TESTE-%%'));
      -- usuário de teste em processo que fica, ou usuário de verdade em processo que sairia
      FOR t IN SELECT f.conrelid::regclass AS tabela, a.attname AS processo, b.attname AS usuario
               FROM pg_constraint f JOIN pg_attribute a ON a.attrelid = f.conrelid AND a.attnum = f.conkey[1]
               JOIN pg_constraint g ON g.conrelid = f.conrelid AND g.contype = 'f' AND g.confrelid = 'usuario'::regclass
               JOIN pg_attribute b ON b.attrelid = g.conrelid AND b.attnum = g.conkey[1]
               WHERE f.contype = 'f' AND f.confrelid = 'processo'::regclass ORDER BY 1, 3 LOOP
        EXECUTE format('SELECT string_agg(DISTINCT p.referencia || '' ('' || $2 || ''): o usuario '' || u.id || CASE WHEN p.id = ANY ($1) '
                       'THEN '', de verdade, mexeu em processo de teste'' ELSE '', de teste, mexeu em processo que nao e de teste'' END, ''; '') '
                       'FROM %%s x JOIN usuario u ON u.id = x.%%I JOIN processo p ON p.id = x.%%I '
                       'WHERE (u.email LIKE ''%%%%@teste.invalid'') = (p.id <> ALL ($1))', t.tabela, t.usuario, t.processo)
          INTO presos USING saem, t.tabela::text;
        IF presos IS NOT NULL THEN
          ligados := ligados || presos;
        END IF;
      END LOOP;
      SELECT string_agg(DISTINCT p.referencia, ', ') INTO presos FROM compra_publicada_do_processo l JOIN processo p ON p.id = l.processo_id
        WHERE l.chave_compra LIKE 'TESTE-%%' AND p.id <> ALL (saem);
      IF presos IS NOT NULL THEN
        ligados := ligados || format('%%s (compra de teste ligada a processo que nao e de teste)', presos);
      END IF;
      IF ligados <> '{}' THEN
        RAISE EXCEPTION 'dado de teste ligado a dado real: nada foi apagado. %%', array_to_string(ligados, '; ');
      END IF;
      FOR t IN SELECT f.conrelid::regclass AS tabela, a.attname AS processo
               FROM pg_constraint f JOIN pg_attribute a ON a.attrelid = f.conrelid AND a.attnum = f.conkey[1]
               WHERE f.contype = 'f' AND f.confrelid = 'processo'::regclass ORDER BY 1 LOOP
        EXECUTE format('DELETE FROM %%s WHERE %%I = ANY ($1)', t.tabela, t.processo) USING saem;
        GET DIAGNOSTICS c = ROW_COUNT; n := n || jsonb_build_object(t.tabela::text, c);
      END LOOP;
      DELETE FROM processo WHERE id = ANY (saem);
      GET DIAGNOSTICS c = ROW_COUNT; n := n || jsonb_build_object('processo', c);
      DELETE FROM leitura_de_documentos_da_compra WHERE chave_compra LIKE 'TESTE-%%';
      GET DIAGNOSTICS c = ROW_COUNT; n := n || jsonb_build_object('leitura_de_documentos_da_compra', c);
      DELETE FROM compra_publicada_do_orgao WHERE chave_origem LIKE 'TESTE-%%';
      GET DIAGNOSTICS c = ROW_COUNT; n := n || jsonb_build_object('compra_publicada_do_orgao', c);
      DELETE FROM usuario WHERE email LIKE '%%@teste.invalid';
      GET DIAGNOSTICS c = ROW_COUNT; n := n || jsonb_build_object('usuario', c);
      RETURN n;
    END
    $c$ $f$, current_schema());
END
$$;
