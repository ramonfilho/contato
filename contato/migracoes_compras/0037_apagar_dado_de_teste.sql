-- Migração do banco do piloto de compras (22/12/2026): um caminho que apaga só o dado gravado como teste.
-- Decisão 84 (Ramon, 22/12/2026): "84 Pode rodar, mas atualiza a permissão para que a deleção seja possível. Ou manda o comando para eu apagar."
-- O problema: o usuário restrito da função do banco só tem SELECT, INSERT e UPDATE, e o histórico do processo não se apaga. A prova no ar
-- do login por secretaria e a do corte de texto precisam gravar de verdade e remover o que gravaram.
-- O caminho: uma função do dono, apagar_dado_de_teste(), que o usuário restrito só executa. Ela apaga uma linha só se o próprio dado
-- diz que é de teste, e esse é o marcador na gravação:
--   usuario.email termina em @teste.invalid (domínio reservado, nunca é de pessoa), processo.referencia começa com TESTE-,
--   compra_publicada_do_orgao.chave_origem começa com TESTE- (e com ela o documento, o texto e as partes).
-- Nenhuma permissão de DELETE é dada em tabela, e o dado real (sem o marcador) não tem como casar. A função recusa, com erro e sem
-- apagar nada, o teste que se ligou a dado real: usuário de teste com movimento ou compra ligada em processo sem o marcador, e compra
-- de teste ligada em processo sem o marcador. A função devolve quantas linhas apagou em cada tabela.
DO $$
BEGIN
  EXECUTE format($f$
    CREATE FUNCTION apagar_dado_de_teste() RETURNS JSONB
      LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, %I AS $c$
    DECLARE
      n JSONB := '{}'::jsonb;
      c INTEGER;
    BEGIN
      IF EXISTS (SELECT 1 FROM movimento_do_processo m JOIN usuario u ON u.id = m.usuario_id JOIN processo p ON p.id = m.processo_id
                 WHERE u.email LIKE '%%@teste.invalid' AND p.referencia NOT LIKE 'TESTE-%%')
         OR EXISTS (SELECT 1 FROM compra_publicada_do_processo l JOIN usuario u ON u.id = l.usuario_id JOIN processo p ON p.id = l.processo_id
                    WHERE u.email LIKE '%%@teste.invalid' AND p.referencia NOT LIKE 'TESTE-%%')
         OR EXISTS (SELECT 1 FROM compra_publicada_do_processo l JOIN processo p ON p.id = l.processo_id
                    WHERE l.chave_compra LIKE 'TESTE-%%' AND p.referencia NOT LIKE 'TESTE-%%') THEN
        RAISE EXCEPTION 'dado de teste ligado a dado real: nada foi apagado';
      END IF;
      DELETE FROM compra_publicada_do_processo l USING processo p
        WHERE p.id = l.processo_id AND (p.referencia LIKE 'TESTE-%%' OR l.chave_compra LIKE 'TESTE-%%');
      GET DIAGNOSTICS c = ROW_COUNT; n := n || jsonb_build_object('compra_publicada_do_processo', c);
      DELETE FROM movimento_do_processo m USING processo p WHERE p.id = m.processo_id AND p.referencia LIKE 'TESTE-%%';
      GET DIAGNOSTICS c = ROW_COUNT; n := n || jsonb_build_object('movimento_do_processo', c);
      DELETE FROM item_do_pedido i USING processo p WHERE p.id = i.processo_id AND p.referencia LIKE 'TESTE-%%';
      GET DIAGNOSTICS c = ROW_COUNT; n := n || jsonb_build_object('item_do_pedido', c);
      DELETE FROM processo WHERE referencia LIKE 'TESTE-%%';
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
REVOKE EXECUTE ON FUNCTION apagar_dado_de_teste() FROM PUBLIC;
