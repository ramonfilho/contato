-- O caminho de volta da migração 0032 (22/12/2026): o banco deixa de gravar as consultas lentas e as esperas por trava, e
-- volta aos valores do grupo de parâmetros padrão.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations). Para voltar
-- atrás na nuvem, o texto daqui entra como a migração seguinte. Nenhum dado se perde: só o registro do Postgres para de
-- receber as linhas novas.

DO $$
BEGIN
  PERFORM pg_advisory_xact_lock(hashtext('0032_registro_das_consultas_lentas'));
  EXECUTE format('ALTER DATABASE %I RESET log_min_duration_statement', current_database());
  EXECUTE format('ALTER DATABASE %I RESET log_lock_waits', current_database());
EXCEPTION WHEN insufficient_privilege THEN
  RAISE NOTICE 'os valores do registro das consultas lentas continuam gravados: o dono não pode apagar';
END $$;
