-- Migração 0077 do banco do piloto de compras (01/01/2027): a troca do item depois que o pedido abre, e o motivo de a IA não ter escolhido o item.
-- NÚMERO: o seguinte ao da linha principal. A fila renumera se outro pacote entrar antes, e nada no conteúdo depende dele.
-- Para que serve: a Decisão 1410 deixa a secretaria trocar o item até a aprovação do estudo técnico. Cada troca guarda o que era, o que ficou e até que linha das outras tabelas valia para o item de antes.
-- Nada do item de antes é apagado: quem lê só conta o que veio depois do corte (contato/troca_do_item.py).
-- Quem grava e lê: contato/troca_do_item.py, sempre em nome de um usuário (contato/acesso_do_piloto.py).

CREATE TABLE troca_do_item (
  id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  processo_id INTEGER NOT NULL REFERENCES processo (id) ON DELETE CASCADE,
  mudou JSONB NOT NULL CHECK (jsonb_typeof(mudou) = 'array' AND mudou <> '[]'),       -- [{item_id, antes, depois}], cada lado com tipo, codigo, descricao, texto, quantidade e unidade
  refaz JSONB NOT NULL CHECK (jsonb_typeof(refaz) = 'array'),                         -- o que já existia e é feito de novo por causa da troca
  corte JSONB NOT NULL CHECK (jsonb_typeof(corte) = 'object'),                        -- {complemento, modelo, documento, andamento}: a última linha de cada tabela que era do item de antes
  titulo TEXT NOT NULL CHECK (length(titulo) BETWEEN 1 AND 300),                      -- o nome da compra com os itens de agora
  usuario_id INTEGER NOT NULL REFERENCES usuario (id),
  feita_em TEXT NOT NULL
);
CREATE INDEX idx_troca_por_processo ON troca_do_item (processo_id, id DESC);

ALTER TABLE troca_do_item ENABLE ROW LEVEL SECURITY;
CREATE POLICY ve_a_troca_do_processo_que_ve ON troca_do_item FOR SELECT TO compras_acesso
  USING (EXISTS (SELECT 1 FROM processo WHERE processo.id = troca_do_item.processo_id));
CREATE POLICY troca_so_no_processo_que_ve_e_em_nome_proprio ON troca_do_item FOR INSERT TO compras_acesso
  WITH CHECK (usuario_id = compras_variavel('app.usuario_id')::integer
              AND EXISTS (SELECT 1 FROM processo WHERE processo.id = troca_do_item.processo_id));
GRANT SELECT ON troca_do_item TO compras_acesso;
GRANT INSERT (processo_id, mudou, refaz, corte, titulo, usuario_id, feita_em) ON troca_do_item TO compras_acesso;

-- a cheia recusou por excesso de perguntas, a sem_resposta não respondeu a tempo. Vazio: a IA respondeu, ou não foi chamada (contato/ia_sem_resposta.py)
ALTER TABLE item_do_pedido ADD COLUMN sem_ia TEXT CHECK (sem_ia IN ('cheia', 'sem_resposta', 'erro'));
GRANT INSERT (sem_ia) ON item_do_pedido TO compras_acesso;

-- O usuário do ar continua sem poder mudar item nem nome de compra. Quem muda é esta função do dono, e só pela linha da troca: não há troca sem registro.
CREATE FUNCTION por_a_troca_do_item() RETURNS TRIGGER
  LANGUAGE plpgsql SECURITY DEFINER SET search_path FROM CURRENT AS $c$
DECLARE
  um JSONB;
  novo JSONB;
BEGIN
  FOR um IN SELECT * FROM jsonb_array_elements(NEW.mudou) LOOP
    novo := um -> 'depois';
    UPDATE item_do_pedido SET tipo = novo ->> 'tipo', codigo = (novo ->> 'codigo')::integer, descricao = novo ->> 'descricao', texto = novo ->> 'texto',
           quantidade = (novo ->> 'quantidade')::numeric, unidade = novo ->> 'unidade', sem_ia = novo ->> 'sem_ia'
     WHERE id = (um ->> 'item_id')::integer AND processo_id = NEW.processo_id;
    IF NOT FOUND THEN
      RAISE EXCEPTION 'o item % nao e do pedido %', um ->> 'item_id', NEW.processo_id;
    END IF;
  END LOOP;
  UPDATE processo SET titulo = NEW.titulo WHERE id = NEW.processo_id;
  RETURN NULL;
END
$c$;
REVOKE EXECUTE ON FUNCTION por_a_troca_do_item() FROM PUBLIC;
CREATE TRIGGER poe_a_troca_do_item AFTER INSERT ON troca_do_item FOR EACH ROW EXECUTE FUNCTION por_a_troca_do_item();
