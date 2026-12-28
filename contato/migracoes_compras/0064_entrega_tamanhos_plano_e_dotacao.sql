-- Migração 0064 do banco do piloto de compras (27/12/2026): a entrega, os tamanhos, a linha do plano anual e a dotação de cada pedido.
-- NÚMERO: a 0058 a 0064 são de outros pacotes em construção no mesmo dia. Esta não depende delas.
-- Para que serve: sem o endereço, o número de entregas e os tamanhos, a empresa não consegue pôr preço. O sistema sugere cada um, diz de onde tirou, e a pessoa confirma ou troca.

-- As dotações da lei do orçamento, por ano. É pública, e quem põe na tabela é contato/orcamento_da_prefeitura.py. O saldo não é público, e a CCOAF confirma depois.
CREATE TABLE dotacao_do_orcamento (
  ano INTEGER NOT NULL,
  ordem INTEGER NOT NULL,                       -- a posição na lei
  unidade TEXT NOT NULL,                        -- o órgão e a unidade, como 1131 (Fundo Municipal de Saúde)
  nome_da_unidade TEXT NOT NULL,
  funcional TEXT NOT NULL,                      -- função, subfunção e programa, como 10.302.0017
  acao TEXT NOT NULL,
  nome_da_acao TEXT NOT NULL,
  natureza TEXT NOT NULL,                       -- a natureza da despesa, com 8 números
  fonte TEXT NOT NULL,
  valor BIGINT NOT NULL,                        -- em reais inteiros, como a lei escreve
  PRIMARY KEY (ano, ordem)
);

-- O que cada compra antiga de Contagem diz sobre a entrega e a dotação, lido do texto dela por contato/passado_das_compras.py.
CREATE TABLE passado_da_compra (
  chave_compra TEXT PRIMARY KEY REFERENCES compra_publicada_do_orgao (chave_origem) ON DELETE CASCADE,
  enderecos JSONB NOT NULL,                     -- [{via, numero, bairro, cep, vezes}], do mais citado ao menos
  prazo JSONB NOT NULL,                         -- {dias, uteis}, ou null
  forma JSONB NOT NULL,                         -- {partes, cada_dias}, ou null
  dotacoes JSONB NOT NULL,                      -- os códigos escritos no texto
  versao TEXT NOT NULL,                         -- a versão da regra de leitura
  lida_em TEXT NOT NULL
);

-- O que foi sugerido e o que a pessoa confirmou. Nada é corrigido por cima: a linha só cresce, e vale a mais nova de cada assunto (e de cada item, nos tamanhos).
CREATE TABLE complemento_do_pedido (
  id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  processo_id INTEGER NOT NULL REFERENCES processo (id),
  assunto TEXT NOT NULL CHECK (assunto IN ('motivo', 'entrega', 'variacao', 'plano', 'dotacao', 'objeto')),    -- objeto: a pesquisa das medidas que formam o preço
  item_id INTEGER REFERENCES item_do_pedido (id),
  valor JSONB NOT NULL CHECK (jsonb_typeof(valor) = 'object'),
  opcoes JSONB NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(opcoes) = 'array'),   -- as outras sugestões, para a pessoa trocar com um clique
  origem TEXT NOT NULL CHECK (length(origem) BETWEEN 1 AND 500),               -- de onde a sugestão saiu, na frase que a tela mostra
  pelo_modelo BOOLEAN NOT NULL DEFAULT FALSE,                                  -- o modelo já leu o plano e o orçamento para este pedido
  confirmado BOOLEAN NOT NULL,
  usuario_id INTEGER NOT NULL REFERENCES usuario (id),
  gravado_em TEXT NOT NULL,
  CHECK ((assunto = 'variacao') = (item_id IS NOT NULL))
);
CREATE INDEX idx_complemento_por_processo ON complemento_do_pedido (processo_id, assunto, item_id, id DESC);

-- A regra de acesso por linha segue a do processo, como na migração 0057
ALTER TABLE complemento_do_pedido ENABLE ROW LEVEL SECURITY;
CREATE POLICY ve_o_complemento_do_processo_que_ve ON complemento_do_pedido FOR SELECT TO compras_acesso
  USING (EXISTS (SELECT 1 FROM processo WHERE processo.id = complemento_do_pedido.processo_id));
CREATE POLICY completa_so_o_processo_que_ve ON complemento_do_pedido FOR INSERT TO compras_acesso
  WITH CHECK (usuario_id = compras_variavel('app.usuario_id')::integer
              AND EXISTS (SELECT 1 FROM processo WHERE processo.id = complemento_do_pedido.processo_id));
GRANT SELECT ON complemento_do_pedido TO compras_acesso;
GRANT INSERT (processo_id, assunto, item_id, valor, opcoes, origem, pelo_modelo, confirmado, usuario_id, gravado_em) ON complemento_do_pedido TO compras_acesso;
