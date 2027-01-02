-- Desfaz a migração 0082 (a data da leitura de cada intenção de registro de preços) do banco do piloto de compras, e o banco volta para a 0081 (02/01/2027).
-- Quando usar: antes de desfazer a 0081 ou uma migração mais antiga, que só se desfaz depois desta.
-- Como rodar, com o dono do banco (compras_admin): psql -v ON_ERROR_STOP=1 --single-transaction -f scripts/desfaz_o_banco_ate_a_0081.sql
-- O que acontece: a cópia das intenções fica vazia e se refaz lendo o governo de novo. As respostas Entrar ou Não entrar ficam, sem o número das que estavam sem leitura. Nenhum pedido muda.
-- O código que usa a 0082 não lê as tabelas sem ela: as páginas abrem com a frase de que a consulta ainda não foi feita.
-- Como se prova: tests/test_intencoes_no_banco.py.
DO $c$
BEGIN
  IF (SELECT max(versao) FROM schema_version) IS DISTINCT FROM 82 THEN
    RAISE EXCEPTION 'o banco nao esta na 0082: nada foi desfeito';
  END IF;
  PERFORM set_config('lock_timeout', '5s', true);
  ALTER TABLE consulta_as_intencoes DROP COLUMN sem_leitura;
  TRUNCATE intencao_de_registro_de_precos;
  ALTER TABLE intencao_de_registro_de_precos DROP COLUMN lida_em, DROP COLUMN tentada_em, ADD COLUMN titulo TEXT NOT NULL, ADD COLUMN valor NUMERIC;
  DELETE FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave IN ('intencoes_de_registro_copiadas_em', 'intencoes_de_registro_fora_do_formato');
  DELETE FROM schema_version WHERE versao = 82;
END
$c$;
