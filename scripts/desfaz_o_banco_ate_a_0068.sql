-- Desfaz as migrações 0069 e 0070 do banco do piloto de compras, e o banco volta para a 0068 (27/12/2026).
-- Quando usar: se a publicação do pacote da lei precisar voltar atrás. O que se perde é só a cópia das leis, que a leitura da noite traz de novo dos portais, e as obrigações, que vêm
-- no pacote. Nenhum dado de compra mora nessas quatro tabelas.
-- Como rodar, com o dono do banco (compras_admin): psql -v ON_ERROR_STOP=1 --single-transaction -f scripts/desfaz_o_banco_ate_a_0068.sql
-- O que acontece: tudo numa transação. Se o banco não estiver na 0070, ele para e nada muda. A função documentos_parados continua fechada, porque reabrir não serve a ninguém.
-- O código publicado depois disto precisa ter só as 68 migrações de antes: com as 70, a publicação seguinte sobe as duas de novo.
-- Como se prova: tests/test_a_lei_sobe_e_desfaz.py, que sobe, desfaz, compara com a 0068 e sobe outra vez.
DO $c$
BEGIN
  IF (SELECT max(versao) FROM schema_version) IS DISTINCT FROM 70 THEN
    RAISE EXCEPTION 'o banco nao esta na 0070: nada foi desfeito';
  END IF;
END
$c$;
DROP TABLE obrigacao_da_lei, leitura_do_artigo, dispositivo_da_lei, lei_guardada;
DELETE FROM schema_version WHERE versao > 68;
