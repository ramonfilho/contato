-- Migração 0047 do banco do piloto de compras (23/12/2026): um caminho que apaga só a decisão de tribunal gravada como teste.
-- Ramon, 22/12/2026, às 11:11:05: "pra mim não tem importância deixar dado de teste no banco, desde que seja removido depois."
-- O problema: a prova da gravação de uma decisão nova (contato/prova_do_par.py --grava) precisa gravar em decisao_do_tribunal e remover o
-- que gravou, e o usuário restrito da função do banco só tem SELECT, INSERT e UPDATE.
-- O caminho: o mesmo da 0037. Uma função do dono, que o usuário restrito só executa e que só apaga a linha cuja chave começa com TESTE-.
-- A chave de decisão de verdade começa pelo número da edição do diário ou por INFORMATIVO-, e nunca casa. A função é separada de
-- apagar_dado_de_teste para a prova das decisões não levar o dado de teste de outra prova que esteja rodando.
-- Saída: as chaves apagadas. Nenhuma tabela nasce nem muda, e nenhum DELETE é dado em tabela.
DO $$
BEGIN
  EXECUTE format($f$
    CREATE FUNCTION apagar_decisao_de_teste() RETURNS JSONB
      LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, %I AS $c$
      WITH apagadas AS (DELETE FROM decisao_do_tribunal WHERE left(chave, 6) = 'TESTE-' RETURNING chave)
      SELECT coalesce(jsonb_agg(chave ORDER BY chave), '[]'::jsonb) FROM apagadas
    $c$ $f$, current_schema());
END
$$;
REVOKE EXECUTE ON FUNCTION apagar_decisao_de_teste() FROM PUBLIC;
