-- Migração 0079 do banco do piloto de compras (02/01/2027): a limpeza de teste deixa a conta das compras de exemplo, e nasce a limpeza de contas escolhidas.
-- Por quê: as seis compras de exemplo das etapas 4 a 9 ficam no site para o Ramon ver ("Não apague ou cancela nada antes da segunda.", 02/01/2027), e a limpeza que cada prova roda no fim as levaria.
-- 1- apagar_contas_de_teste(contas, com_as_marcadas): apaga só as compras abertas por essas contas, o que pende delas e as próprias contas. A conta que não é @teste.invalid para tudo.
--    com_as_marcadas leva também o dado de chave TESTE-, como a limpeza geral. A conferência da 0051 vale igual: conta que fica e conta que sai na mesma compra param tudo, e nada é apagado.
-- 2- apagar_dado_de_teste() passa a chamar a primeira com todas as contas de teste, menos a dos exemplos (compras-de-exemplo@teste.invalid).
-- Não muda tabela nem dado. Quem usa: a operação dado_de_teste.apagar (contato/lambdas/compras_banco.py). Como se prova: tests/test_dado_de_teste.py.
DO $$
BEGIN
  EXECUTE format($f$
    CREATE FUNCTION apagar_contas_de_teste(contas INTEGER[], com_as_marcadas BOOLEAN) RETURNS JSONB
      LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, %I AS $c$
    DECLARE
      n JSONB := '{}'::jsonb;
      c INTEGER;
      saem INTEGER[];
      presos TEXT;
      ligados TEXT[] := '{}';
      t RECORD;
    BEGIN
      SELECT string_agg(c_.id::text, ', ') INTO presos FROM unnest(contas) AS c_ (id) LEFT JOIN usuario u ON u.id = c_.id WHERE u.email IS NULL OR u.email NOT LIKE '%%@teste.invalid';
      IF presos IS NOT NULL THEN
        RAISE EXCEPTION 'nada foi apagado: nao e conta de teste: %%', presos;
      END IF;
      saem := ARRAY(SELECT p.id FROM processo p WHERE p.aberto_por = ANY (contas) OR (com_as_marcadas AND p.aberto_por IS NULL AND p.referencia LIKE 'TESTE-%%'));
      -- conta que sai em processo que fica, ou conta que fica em processo que sairia
      FOR t IN SELECT f.conrelid::regclass AS tabela, a.attname AS processo, b.attname AS usuario
               FROM pg_constraint f JOIN pg_attribute a ON a.attrelid = f.conrelid AND a.attnum = f.conkey[1]
               JOIN pg_constraint g ON g.conrelid = f.conrelid AND g.contype = 'f' AND g.confrelid = 'usuario'::regclass
               JOIN pg_attribute b ON b.attrelid = g.conrelid AND b.attnum = g.conkey[1]
               WHERE f.contype = 'f' AND f.confrelid = 'processo'::regclass ORDER BY 1, 3 LOOP
        EXECUTE format('SELECT string_agg(DISTINCT p.referencia || '' ('' || $2 || ''): o usuario '' || u.id || CASE WHEN p.id = ANY ($1) '
                       'THEN CASE WHEN u.email LIKE ''%%%%@teste.invalid'' THEN '', de outra conta de teste'' ELSE '', de verdade'' END || '', mexeu em processo de teste'' ELSE '', de teste, mexeu em processo que nao e de teste'' END, ''; '') '
                       'FROM %%s x JOIN usuario u ON u.id = x.%%I JOIN processo p ON p.id = x.%%I '
                       'WHERE (u.id = ANY ($3)) = (p.id <> ALL ($1))', t.tabela, t.usuario, t.processo)
          INTO presos USING saem, t.tabela::text, contas;
        IF presos IS NOT NULL THEN
          ligados := ligados || presos;
        END IF;
      END LOOP;
      SELECT string_agg(DISTINCT p.referencia, ', ') INTO presos FROM compra_publicada_do_processo l JOIN processo p ON p.id = l.processo_id
        WHERE com_as_marcadas AND l.chave_compra LIKE 'TESTE-%%' AND p.id <> ALL (saem);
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
      DELETE FROM leitura_de_documentos_da_compra WHERE com_as_marcadas AND chave_compra LIKE 'TESTE-%%';
      GET DIAGNOSTICS c = ROW_COUNT; n := n || jsonb_build_object('leitura_de_documentos_da_compra', c);
      DELETE FROM compra_publicada_do_orgao WHERE com_as_marcadas AND chave_origem LIKE 'TESTE-%%';
      GET DIAGNOSTICS c = ROW_COUNT; n := n || jsonb_build_object('compra_publicada_do_orgao', c);
      DELETE FROM usuario WHERE id = ANY (contas);
      GET DIAGNOSTICS c = ROW_COUNT; n := n || jsonb_build_object('usuario', c);
      RETURN n;
    END
    $c$ $f$, current_schema());
  EXECUTE format($f$
    CREATE OR REPLACE FUNCTION apagar_dado_de_teste() RETURNS JSONB
      LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, %I AS $c$
      SELECT apagar_contas_de_teste(ARRAY(SELECT id FROM usuario WHERE email LIKE '%%@teste.invalid' AND email <> 'compras-de-exemplo@teste.invalid'), true)
    $c$ $f$, current_schema());
END
$$;
REVOKE EXECUTE ON FUNCTION apagar_contas_de_teste(INTEGER[], BOOLEAN) FROM PUBLIC;
