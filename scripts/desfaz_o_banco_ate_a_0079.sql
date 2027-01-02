-- Desfaz a migração 0080 (o que a IA recebeu e respondeu em cada chamada) do banco do piloto de compras, e o banco volta para a 0079 (02/01/2027).
-- Quando usar: para tirar os textos guardados, ou antes de desfazer uma migração mais antiga, que só se desfaz depois desta.
-- Como rodar, com o dono do banco (compras_admin): psql -v ON_ERROR_STOP=1 --single-transaction -f scripts/desfaz_o_banco_ate_a_0079.sql
-- O que acontece: as quatro colunas saem com o que têm. Os tokens, o custo e as linhas ficam. O código que grava as colunas continua no ar: sem elas, ele grava a linha como antes.
-- Como se prova: tests/test_rastro_da_ia_no_banco.py.
DO $c$
BEGIN
  IF (SELECT max(versao) FROM schema_version) IS DISTINCT FROM 80 THEN
    RAISE EXCEPTION 'o banco nao esta na 0080: nada foi desfeito';
  END IF;
  PERFORM set_config('lock_timeout', '5s', true);
  ALTER TABLE chamada_de_ia DROP COLUMN versao_da_instrucao, DROP COLUMN resumo_do_que_a_ia_recebeu, DROP COLUMN o_que_a_ia_recebeu, DROP COLUMN o_que_a_ia_respondeu;
  DELETE FROM schema_version WHERE versao = 80;
END
$c$;
