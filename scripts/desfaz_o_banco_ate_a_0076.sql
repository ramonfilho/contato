-- Desfaz as migrações 0077 e 0078 (o Editar pedido, que põe e tira linha) do banco do piloto de compras (a troca do item), e o banco volta para a 0076 (02/01/2027).
-- Quando usar: sempre que o código da troca do item sair do ar. O código de antes não conhece o corte da troca, e sem este roteiro o estudo, o modelo e os dados do item de antes voltam a valer para o item novo.
-- ORDEM: 1- rode este roteiro com o código da troca ainda no ar. Sem a tabela, ele segue como se nenhuma compra tivesse troca. 2- publique em seguida o código de antes, que tem só as 76 primeiras migrações.
--   Entre os dois passos, trocar o item dá erro e não grava nada.
-- Como rodar, com o dono do banco (compras_admin): psql -v ON_ERROR_STOP=1 --single-transaction -f scripts/desfaz_o_banco_ate_a_0076.sql
-- O que acontece: tudo num bloco só, que vale inteiro ou não vale. Se o banco não estiver na 0078, ou se alguém estiver usando as tabelas por mais de 5 segundos, ele para e nada muda.
--   1- O que era do item de antes, em cada compra com troca, é copiado para o esquema public_copia_da_0077, que o usuário do ar não enxerga, e sai das tabelas: o estudo com as partes e a ficha, o modelo,
--      os envios, os dados do Complete o pedido, o rascunho de antes da troca e a justificativa de seguir sem estudo. O que foi feito depois da troca fica.
--   2- O item novo e o nome novo da compra ficam. A compra para no mesmo ponto em que estava, e a pessoa preenche de novo o que falta. Nenhum texto se perde: ele está na cópia.
--   3- O pedido cancelado volta a aparecer aberto, porque o código de antes não conhece o cancelamento. O aviso do fim diz quantos são, e o registro fica na cópia.
--      A linha tirada do pedido sai da tabela, com cópia, e a que foi posta fica.
--   4- A tabela troca_do_item, a função dela e a coluna item_do_pedido.sem_ia saem, também com cópia.
-- PARA LER o que as pessoas tinham escrito e saiu:
--   SELECT processo_id, assunto, valor FROM public_copia_da_0077.complemento_do_pedido WHERE confirmado ORDER BY processo_id, id;
--   SELECT processo_id, titulo, texto FROM public_copia_da_0077.parte_do_documento WHERE por = 'pessoa' ORDER BY processo_id, id;
--   SELECT processo_id, campo, valor FROM public_copia_da_0077.campo_da_compra WHERE valor IS NOT NULL ORDER BY processo_id, id;
--   SELECT processo_id, campos FROM public_copia_da_0077.rascunho_do_complemento ORDER BY processo_id;
-- A cópia tem texto de gente. Quando ninguém precisar mais dela: DROP SCHEMA public_copia_da_0077 CASCADE;
-- Como se prova: tests/test_o_banco_volta_a_0076.py, que sobe, troca, desfaz, compara com a 0076, lê a compra e sobe outra vez.
DO $c$
DECLARE
  copia TEXT := current_schema() || '_copia_da_0077';
  um RECORD;
  n INTEGER;
  compras INTEGER;
  cancelados INTEGER;
BEGIN
  IF (SELECT max(versao) FROM schema_version) IS DISTINCT FROM 78 THEN
    RAISE EXCEPTION 'o banco nao esta na 0078: nada foi desfeito';
  END IF;
  PERFORM set_config('lock_timeout', '5s', true);
  LOCK TABLE usuario, processo, item_do_pedido, troca_do_item, documento_do_processo, parte_do_documento, ficha_da_compra, escolha_da_compra_parecida, complemento_do_pedido, rascunho_do_complemento,
             andamento_da_compra, campo_da_compra IN ACCESS EXCLUSIVE MODE;
  CREATE TEMP TABLE corte_da_troca ON COMMIT DROP AS
    SELECT DISTINCT ON (processo_id) processo_id, (corte ->> 'documento')::int AS documento, (corte ->> 'modelo')::int AS modelo, (corte ->> 'complemento')::int AS complemento,
           (corte ->> 'andamento')::int AS andamento, (corte ->> 'campo')::int AS campo, feita_em FROM troca_do_item ORDER BY processo_id, id DESC;
  SELECT count(*) INTO compras FROM corte_da_troca;
  SELECT count(DISTINCT processo_id) INTO cancelados FROM campo_da_compra WHERE etapa = 'pedido' AND campo = 'cancelado';

  EXECUTE format('CREATE SCHEMA IF NOT EXISTS %I', copia);
  -- as partes e a ficha vêm antes do documento, que as apagaria junto
  FOR um IN SELECT * FROM (VALUES
    (1, 'parte_do_documento', 't.documento_id <= c.documento'),
    (2, 'ficha_da_compra', 't.documento_id <= c.documento'),
    (3, 'documento_do_processo', 't.id <= c.documento'),
    (4, 'escolha_da_compra_parecida', 't.id <= c.modelo'),
    (5, 'complemento_do_pedido', 't.id <= c.complemento'),
    (6, 'andamento_da_compra', 't.id <= c.andamento'),
    (7, 'rascunho_do_complemento', 't.gravado_em <= c.feita_em'),
    -- a linha vazia é a que a própria troca gravou, e o código de antes não sabe lê-la
    (8, 'campo_da_compra', $q$t.campo IN ('caminho_do_estudo', 'estudo_de_antes', 'porque_sem_estudo', 'forma_do_sistema') AND (t.id <= c.campo OR t.valor IS NULL)$q$)
  ) AS v (ordem, tabela, regra) ORDER BY ordem LOOP
    EXECUTE format('CREATE TABLE IF NOT EXISTS %I.%I AS SELECT t.*, now() AS copiado_em FROM %I t WITH NO DATA', copia, um.tabela, um.tabela);
    EXECUTE format('INSERT INTO %I.%I SELECT t.*, now() FROM %I t JOIN corte_da_troca c USING (processo_id) WHERE %s', copia, um.tabela, um.tabela, um.regra);
    EXECUTE format('DELETE FROM %I t USING corte_da_troca c WHERE t.processo_id = c.processo_id AND %s', um.tabela, um.regra);
  END LOOP;
  EXECUTE format('INSERT INTO %I.campo_da_compra SELECT t.*, now() FROM campo_da_compra t WHERE etapa = ''pedido'' AND campo = ''cancelado''', copia);
  DELETE FROM campo_da_compra WHERE etapa = 'pedido' AND campo = 'cancelado';
  EXECUTE format('CREATE TABLE IF NOT EXISTS %I.troca_do_item AS SELECT t.*, now() AS copiado_em FROM troca_do_item t WITH NO DATA', copia);
  EXECUTE format('INSERT INTO %I.troca_do_item SELECT t.*, now() FROM troca_do_item t', copia);
  GET DIAGNOSTICS n = ROW_COUNT;
  EXECUTE format('CREATE TABLE IF NOT EXISTS %I.item_sem_ia AS SELECT id, processo_id, sem_ia, now() AS copiado_em FROM item_do_pedido WITH NO DATA', copia);
  EXECUTE format('INSERT INTO %I.item_sem_ia SELECT id, processo_id, sem_ia, now() FROM item_do_pedido WHERE sem_ia IS NOT NULL', copia);

  EXECUTE format('CREATE TABLE IF NOT EXISTS %I.item_que_saiu AS SELECT t.*, now() AS copiado_em FROM item_do_pedido t WITH NO DATA', copia);
  EXECUTE format('INSERT INTO %I.item_que_saiu SELECT t.*, now() FROM item_do_pedido t WHERE saiu_em IS NOT NULL', copia);
  DELETE FROM item_do_pedido WHERE saiu_em IS NOT NULL;
  ALTER POLICY ve_o_item_do_processo_que_ve ON item_do_pedido USING (EXISTS (SELECT 1 FROM processo WHERE processo.id = item_do_pedido.processo_id));
  ALTER TABLE item_do_pedido DROP COLUMN saiu_em;

  DROP TABLE troca_do_item;
  DROP FUNCTION por_a_troca_do_item();
  ALTER TABLE item_do_pedido DROP COLUMN sem_ia;
  DELETE FROM schema_version WHERE versao > 76;
  RAISE NOTICE 'o banco voltou para a 0076. No esquema %: % trocas de % compras. Pedidos cancelados que voltam a aparecer abertos: %', copia, n, compras, cancelados;
END
$c$;
