-- Migração 0032 (22/12/2026): o banco da captação passa a gravar no próprio registro toda consulta que passar de 1 segundo,
-- com o texto e o tempo dela, e toda espera longa por trava. É a peça 4 do desenho contra quedas
-- (estrategia/escritorio_2026-10/dados/desenho_contra_quedas_2026-12-22.txt, no projeto empregabilidade), Decisão 89.
--
-- O problema: em 14 dias, 8 rodadas dos programas agendados caíram por consulta lenta, e o banco não guardava nenhuma delas.
--   log_min_duration_statement estava em -1 (desligado) e log_lock_waits em off, no grupo de parâmetros padrão
--   (default.postgres16), que não se edita. Sem esse registro, a causa da queda da cópia levou uma manhã para aparecer.
-- O que muda: os dois valores ficam gravados no próprio banco (ALTER DATABASE ... SET), e valem para toda conexão aberta
--   depois desta migração, sem reiniciar o banco. O desenho previa um grupo de parâmetros próprio, mas nem o usuário dos
--   agentes nem a publicação podem criar grupo de parâmetros (tetos em infra/github/tetos/), e o valor gravado no banco
--   faz o mesmo para estes dois. A outra metade da peça 4 (o caminho de cada consulta lenta pelo auto_explain) precisa
--   do grupo próprio e de um reinício, e fica fora desta migração.
-- Onde se lê: o registro do Postgres vai para o CloudWatch, no grupo /aws/rds/instance/contato-venda/postgresql, desde
--   22/12/2026. A linha de cada consulta lenta começa por "duration: N ms  statement:".
-- Se o dono não puder gravar os valores (o Postgres responde insufficient_privilege), a migração segue sem eles, para não
--   travar as publicações seguintes, e a ausência aparece na hora em pg_db_role_setting, que a consulta.ler lê.
-- A trava consultiva da transação põe em fila as migrações que rodam ao mesmo tempo no mesmo banco. Na nuvem a migração roda
--   uma vez só, mas nos testes cada trabalhador migra o seu esquema dentro do mesmo banco contato_teste, e dois ALTER DATABASE
--   juntos batem na mesma linha de pg_db_role_setting.

DO $$
BEGIN
  PERFORM pg_advisory_xact_lock(hashtext('0032_registro_das_consultas_lentas'));
  EXECUTE format('ALTER DATABASE %I SET log_min_duration_statement = %L', current_database(), '1000');
  EXECUTE format('ALTER DATABASE %I SET log_lock_waits = %L', current_database(), 'on');
EXCEPTION WHEN insufficient_privilege THEN
  RAISE NOTICE 'o registro das consultas lentas ficou desligado: o dono não pode gravar os valores no banco';
END $$;
