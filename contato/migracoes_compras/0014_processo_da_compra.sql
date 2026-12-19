-- Migração 0014 do banco do piloto de compras (19/12/2026): o processo de cada compra, do pedido da secretaria até a
-- assinatura, com a etapa em que a compra está, a data e o motivo de cada devolução e a compra publicada que saiu dele.
-- A tabela processo já existe (migração 0004) e não muda. A etapa não fica guardada nela: é a do último movimento, e
-- processo sem movimento está no pedido. Assim a etapa e o histórico não têm como se contradizer.
-- Quem grava e lê: contato/processo_da_compra.py, em nome de um usuário (contato/acesso_do_piloto.py, acao_do_usuario).

CREATE TABLE etapa_do_processo (
  slug TEXT PRIMARY KEY,
  passo INTEGER NOT NULL UNIQUE CHECK (passo >= 1),  -- o número do passo no fluxo da compra, que dá a ordem das etapas
  nome TEXT NOT NULL
);
INSERT INTO etapa_do_processo (slug, passo, nome) VALUES
  ('pedido', 2, 'Pedido'),
  ('estudo-tecnico', 3, 'Estudo técnico'),
  ('pesquisa-de-precos', 4, 'Pesquisa de preços'),
  ('termo-de-referencia', 5, 'Termo de referência'),
  ('conferencia', 6, 'Conferência'),
  ('requisicao', 7, 'Requisição'),
  ('edital', 8, 'Edital'),
  ('aprovacoes', 9, 'Aprovações'),
  ('publicacao-e-disputa', 10, 'Publicação e disputa'),
  ('vencedor', 11, 'Vencedor'),
  ('contrato', 12, 'Reserva do dinheiro e contrato');

CREATE TABLE movimento_do_processo (
  id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  processo_id INTEGER NOT NULL REFERENCES processo (id),
  tipo TEXT NOT NULL CHECK (tipo IN ('avanco', 'devolucao', 'assinatura')),
  de_etapa TEXT NOT NULL REFERENCES etapa_do_processo (slug),
  para_etapa TEXT NOT NULL REFERENCES etapa_do_processo (slug),
  motivo TEXT CHECK (length(btrim(motivo)) BETWEEN 1 AND 2000),
  usuario_id INTEGER NOT NULL REFERENCES usuario (id),
  feito_em TEXT NOT NULL,
  CHECK ((tipo = 'devolucao') = (motivo IS NOT NULL)),       -- toda devolução tem motivo, e só ela
  CHECK ((tipo = 'assinatura') = (de_etapa = para_etapa))    -- a assinatura fecha a última etapa sem sair dela
);
CREATE INDEX idx_movimento_por_processo ON movimento_do_processo (processo_id, id);
CREATE UNIQUE INDEX uma_assinatura_por_processo ON movimento_do_processo (processo_id) WHERE tipo = 'assinatura';

-- Um processo pode ter mais de uma compra publicada (a licitação repetida, por exemplo), e a mesma compra pode atender
-- mais de um processo (duas secretarias na mesma licitação).
CREATE TABLE compra_publicada_do_processo (
  processo_id INTEGER NOT NULL REFERENCES processo (id),
  chave_compra TEXT NOT NULL REFERENCES compra_publicada_do_orgao (chave_origem),
  usuario_id INTEGER NOT NULL REFERENCES usuario (id),
  ligada_em TEXT NOT NULL,
  PRIMARY KEY (processo_id, chave_compra)
);

-- A regra de acesso por linha segue a do processo, que segue a da secretaria (migração 0004). Quem não vê o processo não lê
-- nem grava nada dele. Não há regra de UPDATE nem de DELETE: o histórico só cresce, e o processo aberto não muda de dono.
ALTER TABLE movimento_do_processo ENABLE ROW LEVEL SECURITY;
ALTER TABLE compra_publicada_do_processo ENABLE ROW LEVEL SECURITY;

CREATE POLICY abre_processo_so_da_secretaria_que_ve ON processo FOR INSERT TO compras_acesso
  WITH CHECK (EXISTS (SELECT 1 FROM secretaria WHERE secretaria.id = processo.secretaria_id)
              AND EXISTS (SELECT 1 FROM sistema WHERE sistema.id = processo.sistema_id));
CREATE POLICY ve_o_movimento_do_processo_que_ve ON movimento_do_processo FOR SELECT TO compras_acesso
  USING (EXISTS (SELECT 1 FROM processo WHERE processo.id = movimento_do_processo.processo_id));
CREATE POLICY move_so_o_processo_que_ve_e_em_nome_proprio ON movimento_do_processo FOR INSERT TO compras_acesso
  WITH CHECK (usuario_id = compras_variavel('app.usuario_id')::integer
              AND EXISTS (SELECT 1 FROM processo WHERE processo.id = movimento_do_processo.processo_id));
CREATE POLICY ve_a_compra_do_processo_que_ve ON compra_publicada_do_processo FOR SELECT TO compras_acesso
  USING (EXISTS (SELECT 1 FROM processo WHERE processo.id = compra_publicada_do_processo.processo_id));
-- Só o setor central liga a compra publicada. Uma secretaria que pudesse ligar leria, pelo próprio processo, a compra de outra.
CREATE POLICY so_o_central_liga_a_compra_publicada ON compra_publicada_do_processo FOR INSERT TO compras_acesso
  WITH CHECK (compras_variavel('app.papel') = 'central'
              AND usuario_id = compras_variavel('app.usuario_id')::integer
              AND EXISTS (SELECT 1 FROM processo WHERE processo.id = compra_publicada_do_processo.processo_id));

GRANT SELECT ON etapa_do_processo, movimento_do_processo, compra_publicada_do_processo TO compras_acesso;
GRANT INSERT (sistema_id, secretaria_id, referencia, titulo, criado_em) ON processo TO compras_acesso;
GRANT INSERT (processo_id, tipo, de_etapa, para_etapa, motivo, usuario_id, feito_em) ON movimento_do_processo TO compras_acesso;
GRANT INSERT ON compra_publicada_do_processo TO compras_acesso;
