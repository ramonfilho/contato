-- Desfaz a migração 0081 (a cópia das intenções de registro de preços) do banco do piloto de compras, e o banco volta para a 0080 (02/01/2027).
-- Quando usar: para tirar a cópia, ou antes de desfazer uma migração mais antiga, que só se desfaz depois desta.
-- Como rodar, com o dono do banco (compras_admin): psql -v ON_ERROR_STOP=1 --single-transaction -f scripts/desfaz_o_banco_ate_a_0080.sql
-- O que acontece: saem a cópia, que se refaz lendo o governo de novo, e as respostas Entrar ou Não entrar de cada compra, que se perdem. Nenhum pedido muda. Sem as tabelas, o código no ar não mostra a consulta.
-- Como se prova: tests/test_intencoes_no_banco.py.
DO $c$
BEGIN
  IF (SELECT max(versao) FROM schema_version) IS DISTINCT FROM 81 THEN
    RAISE EXCEPTION 'o banco nao esta na 0081: nada foi desfeito';
  END IF;
  PERFORM set_config('lock_timeout', '5s', true);
  DROP TABLE consulta_as_intencoes;
  DROP TABLE intencao_de_registro_de_precos;
  DELETE FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = 'intencoes_de_registro_copiadas_em';
  DELETE FROM schema_version WHERE versao = 81;
END
$c$;
