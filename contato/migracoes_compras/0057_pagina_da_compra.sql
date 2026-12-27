-- Migração 0057 do banco do piloto de compras (27/12/2026): a página da compra, com os documentos escritos por partes, quem enviou, aprovou ou devolveu
-- cada etapa, e o responsável e o prazo de cada uma.
-- NÚMERO: a 0054 e a 0055 são da PR 431, e a 0056 é da PR 432. Esta só sobe com elas ou depois delas.
-- Para que serve: a compra anda do pedido até o edital pronto dentro de uma página só, e o texto de cada documento precisa de um lugar no banco. A etapa continua
-- saindo do último movimento (migração 0014), e aqui fica o que acontece dentro de cada etapa.
-- Quem grava e lê: contato/compra_em_andamento.py e contato/documentos_do_processo.py, sempre em nome de um usuário (contato/acesso_do_piloto.py). O programa que
-- escreve os documentos grava pelas mesmas operações, em nome de quem mandou escrever.
-- Nada é corrigido por cima: a parte, o andamento e o campo só crescem, e vale a linha mais nova. Assim o texto de antes de cada correção continua guardado.

-- Uma linha por versão. "Escrever tudo de novo" abre a versão seguinte, e a de antes fica.
CREATE TABLE documento_do_processo (
  id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  processo_id INTEGER NOT NULL REFERENCES processo (id),
  tipo TEXT NOT NULL CHECK (tipo IN ('estudo_tecnico', 'termo_de_referencia', 'requisicao', 'edital', 'minuta_do_contrato')),
  versao INTEGER NOT NULL CHECK (versao >= 1),
  usuario_id INTEGER NOT NULL REFERENCES usuario (id),              -- quem mandou escrever
  redator TEXT CHECK (length(redator) BETWEEN 1 AND 120),           -- o nome do redator que escreveu, dito por ele mesmo
  comecou_em TEXT NOT NULL,
  terminou_em TEXT,                                                 -- vazio enquanto escreve
  chamado_em TEXT NOT NULL,                                         -- a última vez que a tela chamou o redator: a que parou é chamada de novo
  UNIQUE (processo_id, tipo, versao),
  UNIQUE (processo_id, id)                                          -- para a parte só poder apontar para documento do mesmo processo
);

CREATE TABLE parte_do_documento (
  id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  processo_id INTEGER NOT NULL REFERENCES processo (id),
  documento_id INTEGER NOT NULL,
  ordem INTEGER NOT NULL CHECK (ordem BETWEEN 1 AND 200),
  chave TEXT NOT NULL CHECK (length(chave) BETWEEN 1 AND 80),       -- o nome da seção no modelo de Contagem
  titulo TEXT NOT NULL CHECK (length(titulo) BETWEEN 1 AND 300),
  estado TEXT NOT NULL CHECK (estado IN ('fila', 'escrevendo', 'conferindo', 'corrigindo', 'pronta')),
  texto TEXT CHECK (length(texto) <= 60000),                        -- parágrafos separados por linha vazia. O dado que falta fica como [FALTA: o que é]
  quadros JSONB NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(quadros) = 'array'),        -- as tabelas que vêm depois do texto: [{titulo, cabeca, linhas}]
  avisos JSONB NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(avisos) = 'array'),          -- o que o sistema reescreveu sozinho: [{trecho, porque}]
  exigencias JSONB NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(exigencias) = 'array'),  -- as exigências aplicadas: [{id, texto, fonte}]
  por TEXT NOT NULL CHECK (por IN ('sistema', 'pessoa')),
  usuario_id INTEGER NOT NULL REFERENCES usuario (id),
  gravada_em TEXT NOT NULL,
  CHECK (estado <> 'pronta' OR texto IS NOT NULL OR quadros <> '[]'),
  FOREIGN KEY (processo_id, documento_id) REFERENCES documento_do_processo (processo_id, id) ON DELETE CASCADE
);
CREATE INDEX idx_parte_por_documento ON parte_do_documento (documento_id, ordem, id DESC);

-- O que acontece dentro de uma etapa: a secretaria envia, e o setor de compras aprova ou devolve com o motivo. As três aprovações do fim (orçamento, jurídico e
-- autoridade) são registradas pelo setor de compras, e "por" diz de quem é a resposta.
CREATE TABLE andamento_da_compra (
  id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  processo_id INTEGER NOT NULL REFERENCES processo (id),
  etapa TEXT NOT NULL REFERENCES etapa_do_processo (slug),
  acao TEXT NOT NULL CHECK (acao IN ('enviou', 'aprovou', 'devolveu')),
  por TEXT NOT NULL CHECK (por IN ('secretaria', 'compras', 'aprovador', 'orcamento', 'juridico', 'autoridade')),
  motivo TEXT CHECK (length(btrim(motivo)) BETWEEN 1 AND 2000),
  depois_do_movimento INTEGER NOT NULL DEFAULT 0,                   -- o último movimento do processo naquela hora: a resposta de antes de a compra voltar não vale mais
  usuario_id INTEGER NOT NULL REFERENCES usuario (id),              -- quem apertou o botão, também quando foi em nome da secretaria
  feito_em TEXT NOT NULL,
  CHECK ((acao = 'devolveu') = (motivo IS NOT NULL))
);
CREATE INDEX idx_andamento_por_processo ON andamento_da_compra (processo_id, id);

-- O que a pessoa preenche na página da compra. Valor vazio é o campo que ela apagou.
CREATE TABLE campo_da_compra (
  id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  processo_id INTEGER NOT NULL REFERENCES processo (id),
  etapa TEXT NOT NULL CHECK (etapa IN ('pedido', 'modelo', 'estudo-tecnico', 'pesquisa-de-precos', 'termo-de-referencia', 'requisicao', 'edital', 'aprovacoes', 'pronto')),
  campo TEXT NOT NULL CHECK (campo IN ('responsavel', 'prazo', 'processo_no_sei')),
  valor TEXT CHECK (length(valor) BETWEEN 1 AND 200),
  usuario_id INTEGER NOT NULL REFERENCES usuario (id),
  gravado_em TEXT NOT NULL
);
CREATE INDEX idx_campo_por_processo ON campo_da_compra (processo_id, etapa, campo, id DESC);

-- Quem aprova o estudo técnico e o termo de referência de cada secretaria. O decreto 832/2023 (art. 5º) e o 973/2023 (art. 12, III) pedem a aprovação da autoridade
-- competente, ou de quem recebeu a delegação dela, e essa pessoa pode ser da própria secretaria que pediu. Sem ninguém nomeado, aprova o setor de compras.
-- Quem deixa de aprovar ganha a data em retirado_em, e a nomeação de antes continua guardada.
CREATE TABLE aprovador_do_documento (
  id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  usuario_id INTEGER NOT NULL REFERENCES usuario (id) ON DELETE CASCADE,
  secretaria_id INTEGER NOT NULL REFERENCES secretaria (id),
  tipo TEXT NOT NULL CHECK (tipo IN ('estudo_tecnico', 'termo_de_referencia')),
  nomeado_por INTEGER NOT NULL REFERENCES usuario (id) ON DELETE CASCADE,
  nomeado_em TEXT NOT NULL,
  retirado_em TEXT
);
CREATE UNIQUE INDEX uma_nomeacao_em_vigor ON aprovador_do_documento (secretaria_id, tipo, usuario_id) WHERE retirado_em IS NULL;

-- A regra de acesso por linha segue a do processo, que segue a da secretaria (migração 0004). Quem não vê o processo não lê nem grava nada dele, e ninguém grava em
-- nome de outro. Só o setor de compras registra a resposta que não é da secretaria.
ALTER TABLE documento_do_processo ENABLE ROW LEVEL SECURITY;
ALTER TABLE parte_do_documento ENABLE ROW LEVEL SECURITY;
ALTER TABLE andamento_da_compra ENABLE ROW LEVEL SECURITY;
ALTER TABLE campo_da_compra ENABLE ROW LEVEL SECURITY;

CREATE POLICY ve_o_documento_do_processo_que_ve ON documento_do_processo FOR SELECT TO compras_acesso
  USING (EXISTS (SELECT 1 FROM processo WHERE processo.id = documento_do_processo.processo_id));
CREATE POLICY abre_documento_so_no_processo_que_ve ON documento_do_processo FOR INSERT TO compras_acesso
  WITH CHECK (usuario_id = compras_variavel('app.usuario_id')::integer
              AND EXISTS (SELECT 1 FROM processo WHERE processo.id = documento_do_processo.processo_id));
CREATE POLICY termina_so_o_documento_do_processo_que_ve ON documento_do_processo FOR UPDATE TO compras_acesso
  USING (EXISTS (SELECT 1 FROM processo WHERE processo.id = documento_do_processo.processo_id));
CREATE POLICY ve_a_parte_do_processo_que_ve ON parte_do_documento FOR SELECT TO compras_acesso
  USING (EXISTS (SELECT 1 FROM processo WHERE processo.id = parte_do_documento.processo_id));
CREATE POLICY grava_parte_so_no_processo_que_ve ON parte_do_documento FOR INSERT TO compras_acesso
  WITH CHECK (usuario_id = compras_variavel('app.usuario_id')::integer
              AND EXISTS (SELECT 1 FROM processo WHERE processo.id = parte_do_documento.processo_id));
CREATE POLICY ve_o_andamento_do_processo_que_ve ON andamento_da_compra FOR SELECT TO compras_acesso
  USING (EXISTS (SELECT 1 FROM processo WHERE processo.id = andamento_da_compra.processo_id));
CREATE POLICY anda_so_o_processo_que_ve_e_pelo_que_e ON andamento_da_compra FOR INSERT TO compras_acesso
  WITH CHECK (usuario_id = compras_variavel('app.usuario_id')::integer
              AND (por = 'secretaria' OR (por <> 'aprovador' AND compras_variavel('app.papel') = 'central')
                   OR (por = 'aprovador' AND EXISTS (
                     SELECT 1 FROM aprovador_do_documento a JOIN processo p ON p.secretaria_id = a.secretaria_id
                     WHERE p.id = andamento_da_compra.processo_id AND a.usuario_id = compras_variavel('app.usuario_id')::integer
                       AND a.retirado_em IS NULL AND a.tipo = replace(andamento_da_compra.etapa, '-', '_'))))
              AND EXISTS (SELECT 1 FROM processo WHERE processo.id = andamento_da_compra.processo_id));
CREATE POLICY ve_o_campo_do_processo_que_ve ON campo_da_compra FOR SELECT TO compras_acesso
  USING (EXISTS (SELECT 1 FROM processo WHERE processo.id = campo_da_compra.processo_id));
CREATE POLICY preenche_so_o_processo_que_ve ON campo_da_compra FOR INSERT TO compras_acesso
  WITH CHECK (usuario_id = compras_variavel('app.usuario_id')::integer
              AND EXISTS (SELECT 1 FROM processo WHERE processo.id = campo_da_compra.processo_id));

-- quem aprova o quê é público dentro do sistema. Nomeia quem cuida dos usuários (migração 0054), e só na secretaria que ele vê
ALTER TABLE aprovador_do_documento ENABLE ROW LEVEL SECURITY;
CREATE POLICY le_quem_aprova ON aprovador_do_documento FOR SELECT USING (true);
CREATE POLICY nomeia_quem_cuida_dos_usuarios ON aprovador_do_documento FOR INSERT TO compras_acesso
  WITH CHECK (nomeado_por = compras_variavel('app.usuario_id')::integer
              AND (compras_variavel('app.papel') = 'central' OR compras_variavel('app.cria_acessos') = 'sim')
              AND EXISTS (SELECT 1 FROM secretaria WHERE secretaria.id = aprovador_do_documento.secretaria_id));
CREATE POLICY retira_quem_cuida_dos_usuarios ON aprovador_do_documento FOR UPDATE TO compras_acesso
  USING ((compras_variavel('app.papel') = 'central' OR compras_variavel('app.cria_acessos') = 'sim')
         AND EXISTS (SELECT 1 FROM secretaria WHERE secretaria.id = aprovador_do_documento.secretaria_id));
GRANT SELECT ON aprovador_do_documento TO compras_acesso;
GRANT INSERT (usuario_id, secretaria_id, tipo, nomeado_por, nomeado_em) ON aprovador_do_documento TO compras_acesso;
GRANT UPDATE (retirado_em) ON aprovador_do_documento TO compras_acesso;

GRANT SELECT ON documento_do_processo, parte_do_documento, andamento_da_compra, campo_da_compra TO compras_acesso;
GRANT INSERT (processo_id, tipo, versao, usuario_id, redator, comecou_em, chamado_em) ON documento_do_processo TO compras_acesso;
GRANT UPDATE (redator, terminou_em, chamado_em) ON documento_do_processo TO compras_acesso;
GRANT INSERT (processo_id, documento_id, ordem, chave, titulo, estado, texto, quadros, avisos, exigencias, por, usuario_id, gravada_em) ON parte_do_documento TO compras_acesso;
GRANT INSERT (processo_id, etapa, acao, por, motivo, depois_do_movimento, usuario_id, feito_em) ON andamento_da_compra TO compras_acesso;
GRANT INSERT (processo_id, etapa, campo, valor, usuario_id, gravado_em) ON campo_da_compra TO compras_acesso;
