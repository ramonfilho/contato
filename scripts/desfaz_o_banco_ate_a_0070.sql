-- Desfaz as migrações 0071 e 0072 do banco do piloto de compras, e o banco volta para a 0070 (28/12/2026).
-- Quando usar: só se o próprio banco precisar voltar. Para voltar o código do lote 37, o banco fica na 0072, e o pacote da volta leva os dois arquivos .sql: o código de antes não usa nada
-- do que eles criaram, e a publicação recusa o banco que está na frente do pacote.
-- Como rodar, com o dono do banco (compras_admin) e com o código de antes já no ar: psql -v ON_ERROR_STOP=1 --single-transaction -f scripts/desfaz_o_banco_ate_a_0070.sql
-- O que acontece: tudo num bloco só, que vale inteiro ou não vale. Se o banco não estiver na 0072, ou se alguém estiver usando as tabelas por mais de 5 segundos, ele para e nada muda.
--   Os rascunhos de Complete o pedido (rascunho_do_complemento) são texto de gente: cada um é copiado antes para o esquema public_copia_da_0072, que o usuário do ar não enxerga.
--   Os envios guardados (envio_da_tela) não têm texto de ninguém, só o resumo e a resposta. Vão para a mesma cópia, para o envio repetido continuar gravando uma vez só depois da devolução.
--   Enquanto o banco estiver na 0070, ninguém tem rascunho, e o envio que chega duas vezes grava duas vezes, como era antes do lote 37.
--   A extensão pg_prewarm fica: ela só lê, e tirá-la não serve a ninguém. Rodar outra vez mais tarde junta a cópia nova à antiga, sem trocar nenhuma.
-- Depois disto, o código publicado precisa ter só as 70 migrações de antes: com as 72, a publicação seguinte sobe as duas de novo.
-- PARA DEVOLVER a cópia, com o banco outra vez na 0072. A compra que saiu e a conta apagada no meio do caminho ficam de fora, e o que a pessoa já escreveu de novo não é trocado:
--   INSERT INTO rascunho_do_complemento SELECT DISTINCT ON (c.processo_id, c.usuario_id) c.processo_id, c.usuario_id, c.campos, c.chegou, c.gravado_em
--     FROM public_copia_da_0072.rascunho_do_complemento c JOIN processo p ON p.id = c.processo_id JOIN usuario u ON u.id = c.usuario_id AND u.apagada_em IS NULL
--     ORDER BY c.processo_id, c.usuario_id, c.chegou DESC ON CONFLICT DO NOTHING;
--   INSERT INTO envio_da_tela SELECT DISTINCT ON (chave) chave, resposta, feito_em FROM public_copia_da_0072.envio_da_tela ORDER BY chave, copiado_em DESC ON CONFLICT DO NOTHING;
--   DROP SCHEMA public_copia_da_0072 CASCADE;
-- FIM DA DEVOLUÇÃO. Se o banco não for voltar à 0072, só a última linha roda, em até 30 dias, que é quanto dura um rascunho esquecido: nenhuma limpeza do sistema alcança a cópia.
-- Como se prova: tests/test_o_banco_volta_a_0070.py, que sobe, desfaz, compara com a 0070, sobe outra vez e devolve a cópia pelas linhas daqui.
DO $c$
DECLARE
  copia TEXT := current_schema() || '_copia_da_0072';
  rascunhos INTEGER;
  envios INTEGER;
BEGIN
  IF (SELECT max(versao) FROM schema_version) IS DISTINCT FROM 72 THEN
    RAISE EXCEPTION 'o banco nao esta na 0072: nada foi desfeito';
  END IF;
  -- a trava vem antes da cópia, senão o rascunho gravado entre a cópia e o DROP sumiria. processo e usuario entram porque o DROP trava as duas, por causa das ligações
  PERFORM set_config('lock_timeout', '5s', true);
  LOCK TABLE usuario, processo, rascunho_do_complemento, envio_da_tela IN ACCESS EXCLUSIVE MODE;

  EXECUTE format('CREATE SCHEMA IF NOT EXISTS %I', copia);
  EXECUTE format('CREATE TABLE IF NOT EXISTS %I.rascunho_do_complemento AS SELECT r.*, now() AS copiado_em FROM rascunho_do_complemento r WITH NO DATA', copia);
  EXECUTE format('CREATE TABLE IF NOT EXISTS %I.envio_da_tela AS SELECT e.*, now() AS copiado_em FROM envio_da_tela e WITH NO DATA', copia);
  EXECUTE format('INSERT INTO %I.rascunho_do_complemento SELECT r.*, now() FROM rascunho_do_complemento r', copia);
  GET DIAGNOSTICS rascunhos = ROW_COUNT;
  EXECUTE format('INSERT INTO %I.envio_da_tela SELECT e.*, now() FROM envio_da_tela e', copia);
  GET DIAGNOSTICS envios = ROW_COUNT;

  -- 0072
  DROP FUNCTION limpar_rascunho_do_complemento();
  DROP TABLE rascunho_do_complemento;
  -- 0071
  DROP TABLE envio_da_tela;
  DROP FUNCTION reler_as_telas();
  DELETE FROM schema_version WHERE versao > 70;
  RAISE NOTICE 'o banco voltou para a 0070. Copiados para o esquema %: % rascunhos e % envios guardados', copia, rascunhos, envios;
END
$c$;
