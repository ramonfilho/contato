-- Migração do banco do piloto de compras (23/12/2026): a compra parecida que o servidor escolheu para servir de modelo (itens 0.1.4 e 0.1.13).
-- AVISO DE NÚMERO: escrita como 0043, a seguinte à última da main (a 0042). Se outro pacote entrar antes, ela muda de número, e nada no
-- conteúdo depende dele.
-- Decisões do Ramon, 23/12/2026: 138 ("138 - Pode ser."), 140 ("sim, pode ser pelo caminho C, após a avaliação da similaridade entre
-- diferentes tipos de documento.") e 141 ("141, sim."): a escolha vale para a compra inteira e o sistema só pergunta de novo quando falta o
-- documento pedido, a compra sem o documento aparece com aviso, e o redator lê só a compra escolhida.
-- Para que serve: o redator lê daqui qual compra é o modelo, e a frequência com que o servidor troca a primeira sugestão sai daqui.
-- Uma linha por escolha, e nenhuma é apagada nem corrigida: trocar de ideia grava outra linha, e vale a mais nova.
CREATE TABLE escolha_da_compra_parecida (
  id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  processo_id INTEGER NOT NULL REFERENCES processo (id),
  usuario_id INTEGER NOT NULL REFERENCES usuario (id),
  tipo TEXT NOT NULL CHECK (tipo IN ('estudo_tecnico', 'termo_de_referencia', 'edital')),  -- o documento da vez quando ele escolheu
  vale_para TEXT NOT NULL CHECK (vale_para IN ('compra', 'documento')),  -- a compra inteira, ou só o documento que faltava na escolhida
  origem TEXT NOT NULL CHECK (origem IN ('contagem', 'outro_orgao', 'sem_modelo')),
  chave_compra TEXT CHECK (length(chave_compra) BETWEEN 1 AND 200),
  linhas_da_mesma_compra TEXT[] NOT NULL DEFAULT '{}',   -- as chaves da mesma compra no portal (a republicação é outra linha)
  objeto TEXT CHECK (length(objeto) <= 400),              -- copiado, porque a compra de outro órgão não está neste banco
  orgao TEXT CHECK (length(orgao) <= 200),
  mostradas TEXT[] NOT NULL DEFAULT '{}',                 -- as chaves na ordem em que apareceram
  sugerida TEXT,                                          -- a que veio selecionada, nula quando nenhuma veio
  texto_buscado TEXT NOT NULL CHECK (length(texto_buscado) BETWEEN 1 AND 2000),
  escolhida_em TEXT NOT NULL,
  CHECK ((origem = 'sem_modelo') = (chave_compra IS NULL))
);
CREATE INDEX idx_escolha_por_processo ON escolha_da_compra_parecida (processo_id, id DESC);

-- A escolha segue o processo, que segue a secretaria (migração 0004). Quem não vê o processo não lê nem grava escolha dele.
ALTER TABLE escolha_da_compra_parecida ENABLE ROW LEVEL SECURITY;
CREATE POLICY ve_a_escolha_do_processo_que_ve ON escolha_da_compra_parecida FOR SELECT TO compras_acesso
  USING (EXISTS (SELECT 1 FROM processo WHERE processo.id = escolha_da_compra_parecida.processo_id));
CREATE POLICY escolhe_so_no_processo_que_ve_e_em_nome_proprio ON escolha_da_compra_parecida FOR INSERT TO compras_acesso
  WITH CHECK (usuario_id = compras_variavel('app.usuario_id')::integer
              AND EXISTS (SELECT 1 FROM processo WHERE processo.id = escolha_da_compra_parecida.processo_id));
GRANT SELECT ON escolha_da_compra_parecida TO compras_acesso;
GRANT INSERT (processo_id, usuario_id, tipo, vale_para, origem, chave_compra, linhas_da_mesma_compra, objeto, orgao, mostradas, sugerida,
              texto_buscado, escolhida_em) ON escolha_da_compra_parecida TO compras_acesso;

-- A função que apaga só dado de teste (migração 0037, Decisão 84) passa a conhecer esta tabela. O resto dela é igual, e a permissão fica.
DO $$
BEGIN
  EXECUTE format($f$
    CREATE OR REPLACE FUNCTION apagar_dado_de_teste() RETURNS JSONB
      LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, %I AS $c$
    DECLARE
      n JSONB := '{}'::jsonb;
      c INTEGER;
    BEGIN
      IF EXISTS (SELECT 1 FROM movimento_do_processo m JOIN usuario u ON u.id = m.usuario_id JOIN processo p ON p.id = m.processo_id
                 WHERE u.email LIKE '%%@teste.invalid' AND p.referencia NOT LIKE 'TESTE-%%')
         OR EXISTS (SELECT 1 FROM compra_publicada_do_processo l JOIN usuario u ON u.id = l.usuario_id JOIN processo p ON p.id = l.processo_id
                    WHERE u.email LIKE '%%@teste.invalid' AND p.referencia NOT LIKE 'TESTE-%%')
         OR EXISTS (SELECT 1 FROM escolha_da_compra_parecida x JOIN usuario u ON u.id = x.usuario_id JOIN processo p ON p.id = x.processo_id
                    WHERE u.email LIKE '%%@teste.invalid' AND p.referencia NOT LIKE 'TESTE-%%')
         OR EXISTS (SELECT 1 FROM compra_publicada_do_processo l JOIN processo p ON p.id = l.processo_id
                    WHERE l.chave_compra LIKE 'TESTE-%%' AND p.referencia NOT LIKE 'TESTE-%%') THEN
        RAISE EXCEPTION 'dado de teste ligado a dado real: nada foi apagado';
      END IF;
      DELETE FROM compra_publicada_do_processo l USING processo p
        WHERE p.id = l.processo_id AND (p.referencia LIKE 'TESTE-%%' OR l.chave_compra LIKE 'TESTE-%%');
      GET DIAGNOSTICS c = ROW_COUNT; n := n || jsonb_build_object('compra_publicada_do_processo', c);
      DELETE FROM movimento_do_processo m USING processo p WHERE p.id = m.processo_id AND p.referencia LIKE 'TESTE-%%';
      GET DIAGNOSTICS c = ROW_COUNT; n := n || jsonb_build_object('movimento_do_processo', c);
      DELETE FROM item_do_pedido i USING processo p WHERE p.id = i.processo_id AND p.referencia LIKE 'TESTE-%%';
      GET DIAGNOSTICS c = ROW_COUNT; n := n || jsonb_build_object('item_do_pedido', c);
      DELETE FROM escolha_da_compra_parecida x USING processo p WHERE p.id = x.processo_id AND p.referencia LIKE 'TESTE-%%';
      GET DIAGNOSTICS c = ROW_COUNT; n := n || jsonb_build_object('escolha_da_compra_parecida', c);
      DELETE FROM processo WHERE referencia LIKE 'TESTE-%%';
      GET DIAGNOSTICS c = ROW_COUNT; n := n || jsonb_build_object('processo', c);
      DELETE FROM leitura_de_documentos_da_compra WHERE chave_compra LIKE 'TESTE-%%';
      GET DIAGNOSTICS c = ROW_COUNT; n := n || jsonb_build_object('leitura_de_documentos_da_compra', c);
      DELETE FROM compra_publicada_do_orgao WHERE chave_origem LIKE 'TESTE-%%';
      GET DIAGNOSTICS c = ROW_COUNT; n := n || jsonb_build_object('compra_publicada_do_orgao', c);
      DELETE FROM usuario WHERE email LIKE '%%@teste.invalid';
      GET DIAGNOSTICS c = ROW_COUNT; n := n || jsonb_build_object('usuario', c);
      RETURN n;
    END
    $c$ $f$, current_schema());
END
$$;
