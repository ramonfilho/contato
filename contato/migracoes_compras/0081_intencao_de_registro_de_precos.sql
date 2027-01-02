-- Migração 0081 do banco do piloto de compras (02/01/2027): a cópia das intenções de registro de preços que estão no prazo, e a consulta de cada compra a ela.
-- A intenção é o aviso de um órgão de que vai comprar por registro de preços, para outros entrarem junto. O Decreto 846/2023, artigo 12, manda consultar antes de cada compra.
-- NÚMERO: a 0079 é da limpeza do dado de teste e a 0080 é do rastro da IA, que sobem antes. Esta não usa nada delas.
-- De onde vem: a API de dados abertos do Compras.gov.br, sem senha. A busca do governo não procura o item em todas as intenções, e por isso a lista e os itens são copiados.
-- Quem grava e lê as duas tabelas: contato/intencoes_de_registro.py. Na primeira, uma linha por intenção, com os itens dentro: são umas 200 no prazo, e a página procura pelo código do item.
-- A que saiu da lista do governo fica com vale = false e sem os itens, porque o usuário do sistema não apaga linha.
-- O dado é público e igual para todas as secretarias. O papel que lê em nome da pessoa (compras_acesso) não tem permissão aqui.
-- A hora da última cópia inteira mora em identidade_do_banco_e_ponto_de_parada_de_cada_fonte. DESFAZER: scripts/desfaz_o_banco_ate_a_0080.sql.
CREATE TABLE intencao_de_registro_de_precos (
  unidade TEXT NOT NULL CHECK (unidade ~ '^\d{6}$'),              -- o código, no governo, de quem está comprando
  ano INTEGER NOT NULL,
  sequencial INTEGER NOT NULL,
  orgao TEXT NOT NULL,
  titulo TEXT NOT NULL,
  aberta_em DATE,
  fim_em DATE NOT NULL,                                           -- até que dia dá para pedir para entrar, na estimativa de quem compra
  valor NUMERIC,                                                  -- o total estimado. Serve para ver que a intenção mudou e reler os itens dela
  vale BOOLEAN NOT NULL DEFAULT true,
  itens JSONB,                                                    -- vazio enquanto os itens não foram copiados
  codigos TEXT[] NOT NULL DEFAULT '{}',                           -- 'material 407218' de cada item, para a procura não abrir os itens
  vista_em TIMESTAMPTZ NOT NULL,                                  -- a última cópia em que ela estava na lista do governo
  PRIMARY KEY (unidade, ano, sequencial),
  CHECK (itens IS NOT NULL OR codigos = '{}')
);
CREATE INDEX intencao_que_vale ON intencao_de_registro_de_precos (fim_em) WHERE vale;

-- O que a compra viu na cópia, e se a secretaria entra com o outro órgão ou não (Decisão 424, 02/01/2027). O artigo 12 manda consultar e decidir, e o estudo técnico leva as duas coisas.
-- Cada resposta é uma linha nova, e vale a última. O que foi visto fica guardado inteiro, porque a intenção sai da cópia depois do prazo e o estudo continua dizendo o que havia no dia.
CREATE TABLE consulta_as_intencoes (
  id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  processo_id INTEGER NOT NULL REFERENCES processo (id) ON DELETE CASCADE,
  codigos TEXT[] NOT NULL,                                        -- os itens procurados. Se o pedido trocar de item, a consulta não vale mais
  copiada_em TIMESTAMPTZ NOT NULL,                                -- a hora da cópia em que se procurou
  achadas JSONB NOT NULL CHECK (jsonb_typeof(achadas) = 'array'),
  resposta TEXT CHECK (resposta IN ('entrar', 'nao')),            -- vazia quando ninguém comprava o item, ou quando a pessoa ainda não respondeu
  qual TEXT,                                                      -- a intenção em que a secretaria entra: unidade-ano-sequencial
  usuario_id INTEGER NOT NULL REFERENCES usuario (id),
  gravada_em TEXT NOT NULL,
  CHECK (resposta IS NULL OR achadas <> '[]'),
  CHECK ((resposta IS NOT DISTINCT FROM 'entrar') = (qual IS NOT NULL))
);
CREATE INDEX idx_intencoes_por_processo ON consulta_as_intencoes (processo_id, id DESC);

ALTER TABLE consulta_as_intencoes ENABLE ROW LEVEL SECURITY;
CREATE POLICY ve_a_consulta_do_processo_que_ve ON consulta_as_intencoes FOR SELECT TO compras_acesso
  USING (EXISTS (SELECT 1 FROM processo WHERE processo.id = consulta_as_intencoes.processo_id));
CREATE POLICY responde_so_no_processo_que_ve_e_em_nome_proprio ON consulta_as_intencoes FOR INSERT TO compras_acesso
  WITH CHECK (usuario_id = compras_variavel('app.usuario_id')::integer
              AND EXISTS (SELECT 1 FROM processo WHERE processo.id = consulta_as_intencoes.processo_id));
GRANT SELECT ON consulta_as_intencoes TO compras_acesso;
GRANT INSERT (processo_id, codigos, copiada_em, achadas, resposta, qual, usuario_id, gravada_em) ON consulta_as_intencoes TO compras_acesso;
