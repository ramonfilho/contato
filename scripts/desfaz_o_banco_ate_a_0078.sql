-- Desfaz a migração 0079 (o que a IA recebeu e respondeu em cada chamada) do banco do piloto de compras, e o banco volta para a 0078 (02/01/2027).
-- Quando usar: para tirar os textos guardados, ou antes do scripts/desfaz_o_banco_ate_a_0076.sql, que só roda com o banco na 0078.
-- Como rodar, com o dono do banco (compras_admin): psql -v ON_ERROR_STOP=1 --single-transaction -f scripts/desfaz_o_banco_ate_a_0078.sql
-- O que acontece: as quatro colunas saem com o que têm. Os tokens, o custo e as linhas ficam. O código que grava as colunas continua no ar: sem elas, ele grava a linha como antes.
-- Como se prova: tests/test_rastro_da_ia_no_banco.py.
DO $c$
BEGIN
  IF (SELECT max(versao) FROM schema_version) IS DISTINCT FROM 79 THEN
    RAISE EXCEPTION 'o banco nao esta na 0079: nada foi desfeito';
  END IF;
  PERFORM set_config('lock_timeout', '5s', true);
  ALTER TABLE chamada_de_ia DROP COLUMN versao_da_instrucao, DROP COLUMN resumo_do_que_a_ia_recebeu, DROP COLUMN o_que_a_ia_recebeu, DROP COLUMN o_que_a_ia_respondeu;
  DELETE FROM schema_version WHERE versao > 78;
END
$c$;
