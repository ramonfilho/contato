-- A releitura das telas depois da carga da noite (27/12/2026). A carga passa por tanta tabela que tira da memória do banco as que as telas usam, e a primeira página da manhã saía
-- entre 1,1 e 1,6 segundo, contra 0,12 no meio das outras. O leitor das 5 h, que é a última rotina antes do expediente, termina chamando esta função.
-- Entra: nada. O que acontece: as tabelas e os índices mais usados, até 96 MB e nenhum com mais de 32 MB, voltam para a memória. Sai: quantos e quantos MB.
-- A base de preços e o texto dos documentos passam de 32 MB e ficam de fora: eles tirariam os outros. O pg_prewarm só lê, e o RDS já o traz.
DO $extensao$
BEGIN
  CREATE EXTENSION IF NOT EXISTS pg_prewarm SCHEMA public;
EXCEPTION WHEN unique_violation OR duplicate_object THEN
  NULL;      -- dois bancos de teste do mesmo servidor chegaram juntos aqui, e o outro acabou de criá-la
END $extensao$;

DO $fora$
BEGIN
  EXECUTE format($f$
    CREATE FUNCTION reler_as_telas() RETURNS TABLE (relidas integer, mb numeric)
      LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, %I AS $c$
      WITH partes AS (
        SELECT s.relid AS parte, coalesce(s.seq_scan, 0) + coalesce(s.idx_scan, 0) AS usos FROM pg_stat_user_tables s WHERE s.schemaname = %L
        UNION ALL SELECT i.indexrelid, coalesce(i.idx_scan, 0) FROM pg_stat_user_indexes i WHERE i.schemaname = %L
      ), medidas AS (SELECT parte, usos, pg_relation_size(parte) AS bytes FROM partes WHERE usos > 0),
      escolhidas AS (
        SELECT parte, bytes, sum(bytes) OVER (ORDER BY usos DESC, parte) AS ate FROM medidas WHERE bytes BETWEEN 1 AND 32 * 1024 * 1024
      )
      SELECT count(public.pg_prewarm(parte::regclass))::integer, coalesce(round(sum(bytes) / 1048576.0, 1), 0) FROM escolhidas WHERE ate <= 96 * 1024 * 1024
    $c$
  $f$, current_schema(), current_schema(), current_schema());
END $fora$;
REVOKE EXECUTE ON FUNCTION reler_as_telas() FROM PUBLIC;

-- O envio que chega duas vezes grava uma vez só (28/12/2026). Quando o sistema não responde, a página guarda o que a pessoa escreveu e manda de novo sozinha
-- (contato/envio_unico.py). A primeira vez pode ter sido gravada com a resposta perdida no caminho.
-- Entrada: o resumo (sha256) do número do envio, da operação e do que foi escrito, na mesma transação da gravação. O texto não entra.
-- Saída: a resposta que a operação deu, para o envio repetido receber a mesma. A tabela nasce vazia, e nada é apagado nem regravado.
CREATE TABLE envio_da_tela (
    chave TEXT PRIMARY KEY CHECK (chave ~ '^[0-9a-f]{64}$'),
    resposta JSONB,
    feito_em TIMESTAMPTZ NOT NULL DEFAULT now()
);
