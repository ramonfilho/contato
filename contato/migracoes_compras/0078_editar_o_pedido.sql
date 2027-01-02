-- Migração 0078 do banco do piloto de compras (02/01/2027): o Editar pedido também põe e tira linha do pedido aberto. Depende da 0077.
-- A linha tirada não é apagada: ela ganha a hora em que saiu, e a regra de acesso a esconde de todas as telas. O que era dela, como os preços, sai junto sem outra mudança.
-- Em troca_do_item.mudou, a linha posta vem com "antes" vazio, e a tirada, com "depois" vazio. Quem grava: contato/troca_do_item.py.
ALTER TABLE item_do_pedido ADD COLUMN saiu_em TEXT;
ALTER POLICY ve_o_item_do_processo_que_ve ON item_do_pedido
  USING (saiu_em IS NULL AND EXISTS (SELECT 1 FROM processo WHERE processo.id = item_do_pedido.processo_id));

CREATE OR REPLACE FUNCTION por_a_troca_do_item() RETURNS TRIGGER
  LANGUAGE plpgsql SECURITY DEFINER SET search_path FROM CURRENT AS $c$
DECLARE
  um JSONB;
  novo JSONB;
BEGIN
  FOR um IN SELECT * FROM jsonb_array_elements(NEW.mudou) LOOP
    novo := um -> 'depois';
    IF jsonb_typeof(novo) = 'null' THEN
      UPDATE item_do_pedido SET saiu_em = NEW.feita_em WHERE id = (um ->> 'item_id')::integer AND processo_id = NEW.processo_id AND saiu_em IS NULL;
    ELSE
      UPDATE item_do_pedido SET tipo = novo ->> 'tipo', codigo = (novo ->> 'codigo')::integer, descricao = novo ->> 'descricao', texto = novo ->> 'texto',
             quantidade = (novo ->> 'quantidade')::numeric, unidade = novo ->> 'unidade', sem_ia = novo ->> 'sem_ia'
       WHERE id = (um ->> 'item_id')::integer AND processo_id = NEW.processo_id AND saiu_em IS NULL;
    END IF;
    IF NOT FOUND THEN
      RAISE EXCEPTION 'o item % nao e do pedido %', um ->> 'item_id', NEW.processo_id;
    END IF;
  END LOOP;
  IF NOT EXISTS (SELECT 1 FROM item_do_pedido WHERE processo_id = NEW.processo_id AND saiu_em IS NULL) THEN
    RAISE EXCEPTION 'o pedido % ficaria sem item', NEW.processo_id;
  END IF;
  UPDATE processo SET titulo = NEW.titulo WHERE id = NEW.processo_id;
  RETURN NULL;
END
$c$;
