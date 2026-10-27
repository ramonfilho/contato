-- 0001_init.sql: o esquema dos sistemas de contato, refeito na revisão de 23/10/2026, consertado
-- na tarde do mesmo dia e ajustado no fim da tarde depois das duas conferências (17 tabelas, 4 visões
-- e 3 gatilhos, sem dado de negócio no banco real ainda).
-- Vale igual para venda.db e partido.db (engenharia 3.1: código igual, dado separado).
-- As tabelas schema_version e meta são criadas pelo db.py antes desta migração.
--
-- O dicionário completo (cada tabela, cada coluna, exemplo, quem escreve e quem lê, as consultas)
-- está em docs/banco_de_dados.md. O teste tests/test_documentacao_banco.py falha quando uma tabela
-- ou coluna daqui não aparece lá. O que mudou em relação ao esquema antigo de 37 tabelas está em
-- docs/revisao_banco/03_o_que_mudou.md, e as migrações antigas em docs/revisao_banco/arquivo/.
--
-- Regras do desenho:
--   1- Toda data e hora é texto ISO 8601 no fuso de Brasília, fixo em -03:00, qualquer que seja o fuso
--      da máquina (db.agora_iso). O dia é substr(coluna, 1, 10), e hoje no SQL é date('now', '-3 hours').
--   2- Nenhuma coluna de CPF, título de eleitor ou doação, nos dois bancos.
--   3- Toda ligação entre tabelas é chave estrangeira declarada, e o db.py liga PRAGMA foreign_keys.
--   4- Valor de lista fechada tem CHECK. Um erro de grafia falha na hora em vez de sumir da consulta.
--      Data e hora têm CHECK de formato: hora termina em -03:00 e data é AAAA-MM-DD válida.
--   5- Apagar uma pessoa apaga em cascata as portas, as mensagens e as respostas dela, inclusive a
--      resposta que chegou sem casar e cujo remetente é o endereço de uma porta apagada (gatilho
--      porta_apaga_resposta_solta), menos o "sair" ainda não tratado. O prazo de guarda do partido mora só em pessoa.eliminar_em, e o
--      hash em nao_contatar fica.
--   6- O endereço da porta é gravado já normalizado (nao_contatar.normalizar_endereco): e-mail e perfil em
--      minúsculas e sem @ na frente, telefone só com os dígitos, com DDD e sem o 55. O CHECK recusa o resto.

-- 1. Os lugares e as pessoas (dado público, carregado das fontes).

CREATE TABLE municipio (
  ibge TEXT PRIMARY KEY CHECK (length(ibge) = 7),   -- código de 7 dígitos do IBGE
  nome TEXT NOT NULL,
  uf TEXT NOT NULL CHECK (length(uf) = 2),
  sg_ue_tse TEXT,                                   -- código da cidade no TSE
  populacao INTEGER CHECK (populacao >= 0),
  regiao_imediata TEXT,
  dist_bh_km REAL CHECK (dist_bh_km >= 0),
  nota REAL CHECK (nota BETWEEN 0 AND 10),          -- nota do calendário (contato/calendario.py)
  onda INTEGER CHECK (onda >= 1),                   -- número da onda de venda, gravado uma vez
  atualizado_em TEXT
);

CREATE TABLE orgao (
  cnpj TEXT PRIMARY KEY CHECK (length(cnpj) = 14),  -- 14 dígitos, sem ponto nem barra
  ibge TEXT NOT NULL REFERENCES municipio (ibge),
  tipo TEXT NOT NULL CHECK (tipo IN ('prefeitura', 'camara', 'fundo_saude', 'fundo_assistencia',
                                     'saae', 'rpps', 'consorcio', 'autarquia', 'outro')),
  razao TEXT NOT NULL,
  codigo_unidade_pncp TEXT,                         -- quando o PNCP publica por unidade diferente do CNPJ
  site TEXT,                                        -- o endereço do site que o leitor 3.4 achou e que abriu
  portal_url TEXT,                                  -- o endereço do portal de transparência (3.5)
  portal_fornecedor TEXT,                           -- a empresa que faz o portal de transparência (3.5)
  horario_atendimento TEXT,                         -- o horário de atendimento publicado (5.1)
  fonte TEXT,                                       -- de onde veio a linha: receita_2026-10, siconfi, pncp
  atualizado_em TEXT
);

CREATE TABLE pessoa (
  id INTEGER PRIMARY KEY,
  cnpj_orgao TEXT REFERENCES orgao (cnpj),          -- o órgão onde a pessoa trabalha
  ibge TEXT REFERENCES municipio (ibge),            -- a cidade, só quando a pessoa não tem órgão
  nome TEXT NOT NULL,
  cargo TEXT,                                       -- o cargo como a fonte escreveu
  pasta TEXT,                                       -- a secretaria ou o setor
  papel_publico TEXT NOT NULL CHECK (papel_publico IN ('prefeito', 'vice', 'secretario', 'chefe_gabinete',
                                     'diretor', 'controlador', 'procurador', 'servidor', 'vereador',
                                     'nao_eleito', 'suplente', 'lideranca')),
  fonte TEXT NOT NULL,                              -- tse_2024, dom_amm, pncp, portal, sapl, varredura
  id_fonte TEXT,                                    -- o identificador público na fonte (SQ_CANDIDATO do TSE)
  url_fonte TEXT,
  data_ato TEXT CHECK (data_ato IS NULL OR date(data_ato) IS data_ato),  -- data do ato que deu o cargo (nomeação, posse)
  cargo_ate TEXT CHECK (cargo_ate IS NULL OR date(cargo_ate) IS cargo_ate),  -- data em que deixou o cargo, nulo enquanto está nele
  base_legal TEXT,                                  -- legitimo_interesse_LIA_v1, consentimento
  liberado_em TEXT CHECK (liberado_em IS NULL OR date(liberado_em) IS liberado_em),  -- só no partido: quando o quem_quando liberou
  eliminar_em TEXT CHECK (eliminar_em IS NULL OR date(eliminar_em) IS eliminar_em),  -- só no partido: o prazo de guarda
  lido_em TEXT,
  CHECK ((cnpj_orgao IS NULL) <> (ibge IS NULL))    -- ou tem órgão, ou tem cidade, nunca os dois
);                                                  -- sem CPF, sem título de eleitor, sem telefone pessoal
-- A carga das fontes pode rodar de novo sem duplicar gente: a mesma fonte não tem o mesmo id duas vezes.
CREATE UNIQUE INDEX idx_pessoa_fonte ON pessoa (fonte, id_fonte) WHERE id_fonte IS NOT NULL;

-- 2. As portas: cada jeito de chegar em alguém (e-mail, telefone, perfil, formulário).

CREATE TABLE porta (
  id INTEGER PRIMARY KEY,
  cnpj_orgao TEXT REFERENCES orgao (cnpj) ON DELETE CASCADE,       -- dono quando é porta de equipe
  pessoa_id INTEGER REFERENCES pessoa (id) ON DELETE CASCADE,      -- dono quando é porta pessoal
  canal TEXT NOT NULL CHECK (canal IN ('email', 'telefone', 'whatsapp', 'instagram', 'facebook',
                                       'linkedin', 'formulario')),
  endereco TEXT NOT NULL,                           -- o e-mail, o número, o perfil ou a URL do formulário
  setor TEXT CHECK (setor IN ('atendimento', 'ouvidoria', 'licitacao', 'gabinete', 'institucional')),
  origem TEXT NOT NULL,                             -- receita, pncp, site_prefeitura, sapl, tse_2024,
                                                    -- busca_instagram, varredura, indicacao_com_sim,
                                                    -- a_propria_pessoa
  fonte_url TEXT,
  lido_em TEXT,
  ordem INTEGER CHECK (ordem >= 1),                 -- posição na fila do dono, o levantamento preenche
  estado TEXT NOT NULL DEFAULT 'por_tentar' CHECK (estado IN ('por_tentar', 'tentada', 'falhou',
                                                              'respondeu', 'desatualizada')),
  tentada_em TEXT,
  falhou_motivo TEXT,
  bio TEXT,                                         -- só em perfil: a bio lida na página (7.4)
  link_externo TEXT,                                -- só em perfil: o link da bio (7.4)
  cidade_lida TEXT,                                 -- só em perfil: a cidade que o perfil declara (7.4, 9.4)
  CHECK ((cnpj_orgao IS NULL) <> (pessoa_id IS NULL)), -- um dono só: o órgão ou a pessoa
  -- o endereço já normalizado, igual ao de nao_contatar.normalizar_endereco
  CHECK (endereco <> '' AND endereco = trim(endereco, char(32, 9, 10, 13, 160)) AND CASE
    WHEN canal IN ('telefone', 'whatsapp') THEN endereco NOT GLOB '*[^0-9]*' AND length(endereco) IN (10, 11)
         AND NOT (length(endereco) = 10 AND substr(endereco, 3, 1) IN ('6', '7', '8', '9'))
    WHEN canal = 'formulario' THEN 1
    ELSE endereco = lower(endereco) AND substr(endereco, 1, 1) <> '@' END)
);
CREATE UNIQUE INDEX idx_porta_orgao_unica ON porta (cnpj_orgao, canal, endereco) WHERE cnpj_orgao IS NOT NULL;
CREATE UNIQUE INDEX idx_porta_pessoa_unica ON porta (pessoa_id, canal, endereco) WHERE pessoa_id IS NOT NULL;
CREATE INDEX idx_porta_estado ON porta (estado, ordem);

-- 3. A negociação: uma linha por órgão e produto na venda, uma por cidade no partido (a comissão).
--    O produto é o identificador do catálogo instancias/produtos.toml (contato/config.py, produtos()).

CREATE TABLE oportunidade (
  id INTEGER PRIMARY KEY,
  cnpj_orgao TEXT REFERENCES orgao (cnpj),          -- venda: o órgão que compra
  ibge TEXT REFERENCES municipio (ibge),            -- partido: a cidade da comissão
  produto TEXT CHECK (produto NOT GLOB '*[^a-z0-9_]*' AND length(produto) >= 2),  -- venda: o produto
  etapa TEXT NOT NULL DEFAULT 'fila' CHECK (etapa IN (
    'fila', 'contato', 'interesse', 'pediu_orcamento', 'reuniao', 'cotacao_enviada', 'dispensa_aberta',
    'proposta_enviada', 'ganhou', 'empenhado', 'perdeu', 'fora',
    'sem_orgao', 'conversa', 'documentos', 'designada', 'anotada_sgip')),
  caminho TEXT CHECK (caminho IN ('dispensa_sem_disputa', 'dispensa_com_disputa', 'adesao', 'pregao')),
  valor REAL CHECK (valor >= 0),                    -- reais por ano
  prazo TEXT,                                       -- data limite do passo seguinte
  humano TEXT,                                      -- quem segura o passo seguinte, nulo quando é o robô
  motivo TEXT,
  controle_pncp TEXT,                               -- número de controle do PNCP da dispensa ou do edital
  link TEXT,                                        -- onde a proposta é entregue
  encerra_em TEXT,                                  -- quando fecha o prazo de proposta
  pacote TEXT,                                      -- pasta com orçamento, declarações e certidões
  vigencia_fim TEXT,                                -- fim do contrato (venda) ou da comissão (partido)
  reuniao_pedida_em TEXT CHECK (reuniao_pedida_em IS NULL OR (reuniao_pedida_em GLOB '????-??-??T??:??:??-03:00' AND datetime(reuniao_pedida_em) IS NOT NULL)),  -- quando pediu reunião ou visita (mede o gargalo)
  visita_em TEXT,
  visita_resultado TEXT,
  criada_em TEXT NOT NULL CHECK (criada_em IS NULL OR (criada_em GLOB '????-??-??T??:??:??-03:00' AND datetime(criada_em) IS NOT NULL)),
  atualizado_em TEXT,
  CHECK ((cnpj_orgao IS NULL) <> (ibge IS NULL)),   -- o alvo é o órgão ou a cidade, nunca os dois
  CHECK ((cnpj_orgao IS NULL) = (produto IS NULL)), -- a venda tem produto, o partido não tem
  CHECK (CASE WHEN cnpj_orgao IS NOT NULL           -- a etapa é da venda no órgão e do partido na cidade
    THEN etapa IN ('fila', 'contato', 'interesse', 'pediu_orcamento', 'reuniao', 'cotacao_enviada', 'dispensa_aberta',
                   'proposta_enviada', 'ganhou', 'empenhado', 'perdeu', 'fora')
    ELSE etapa IN ('fila', 'sem_orgao', 'conversa', 'documentos', 'designada', 'anotada_sgip', 'perdeu', 'fora') END)
);
CREATE UNIQUE INDEX idx_oportunidade_orgao ON oportunidade (cnpj_orgao, produto) WHERE cnpj_orgao IS NOT NULL;
CREATE UNIQUE INDEX idx_oportunidade_cidade ON oportunidade (ibge) WHERE ibge IS NOT NULL;

-- 4. As nossas contas, o que sai por elas, o que volta e os bloqueios.

CREATE TABLE conta_envio (
  id INTEGER PRIMARY KEY,
  canal TEXT NOT NULL CHECK (canal IN ('email', 'telefone', 'whatsapp', 'instagram', 'facebook', 'linkedin')),
  identificador TEXT NOT NULL,                      -- usuário, e-mail ou número, sem senha
  papel TEXT NOT NULL DEFAULT 'envia' CHECK (papel IN ('envia', 'le', 'reserva')),
  perfil_navegador TEXT,                            -- pasta do perfil persistente do Playwright
  pessoa_dona TEXT,                                 -- no partido, a pessoa do partido dona da conta
  estado TEXT NOT NULL DEFAULT 'ativa' CHECK (estado IN ('ativa', 'pausada', 'so_leitura', 'aposentada')),
  teto_dia INTEGER CHECK (teto_dia >= 0),           -- envios permitidos hoje, recalculado pelo guarda às 07:00
  aquecimento_inicio TEXT CHECK (aquecimento_inicio IS NULL OR date(aquecimento_inicio) IS aquecimento_inicio)  -- data em que a conta começou a aquecer
);
-- a mesma conta não entra duas vezes, nem com diferença de caixa ou de espaço
CREATE UNIQUE INDEX idx_conta_unica ON conta_envio (canal, lower(trim(identificador)));

CREATE TABLE mensagem (
  id INTEGER PRIMARY KEY,
  chave_envio TEXT NOT NULL UNIQUE CHECK (length(chave_envio) = 64 AND chave_envio NOT GLOB '*[^0-9a-f]*'),  -- sha256(instancia, destino, canal, passo[, resposta_id]), envio.py
  porta_id INTEGER NOT NULL REFERENCES porta (id) ON DELETE CASCADE,
  conta_id INTEGER REFERENCES conta_envio (id),     -- a conta que enviou, nula enquanto está na fila
  passo TEXT NOT NULL CHECK (passo IN ('primeira', 'cobranca_1', 'cobranca_2', 'resposta')),
  resposta_id INTEGER REFERENCES resposta (id) ON DELETE CASCADE,  -- no passo resposta: a resposta respondida
  run_id TEXT REFERENCES runs (run_id),             -- a rodada do job que escreveu a mensagem
  texto TEXT NOT NULL,
  gerado_por TEXT NOT NULL CHECK (gerado_por IN ('modelo', 'molde', 'pessoa')),
  checado_em TEXT CHECK (checado_em IS NULL OR (checado_em GLOB '????-??-??T??:??:??-03:00' AND datetime(checado_em) IS NOT NULL)),  -- quando o checa_texto aprovou
  estado TEXT NOT NULL DEFAULT 'fila' CHECK (estado IN ('fila', 'enviando', 'enviada', 'falhou')),
  agendada_para TEXT CHECK (agendada_para IS NULL OR (agendada_para GLOB '????-??-??T??:??:??-03:00' AND datetime(agendada_para) IS NOT NULL)),  -- a próxima tentativa
  enviando_em TEXT CHECK (enviando_em IS NULL OR (enviando_em GLOB '????-??-??T??:??:??-03:00' AND datetime(enviando_em) IS NOT NULL)),
  enviada_em TEXT CHECK (enviada_em IS NULL OR (enviada_em GLOB '????-??-??T??:??:??-03:00' AND datetime(enviada_em) IS NOT NULL)),
  conferida INTEGER NOT NULL DEFAULT 0 CHECK (conferida IN (0, 1)),  -- 1 quando a bolha ou o tique foi visto
  referencia TEXT,                                  -- id da thread, do chat ou Message-ID
  tentativas INTEGER NOT NULL DEFAULT 0 CHECK (tentativas BETWEEN 0 AND 3),  -- engenharia 3.4: no máximo 3
  erro TEXT,                                        -- o último erro
  classe_erro TEXT CHECK (classe_erro IN ('passageiro', 'permanente')),
  criada_em TEXT NOT NULL CHECK (criada_em IS NULL OR (criada_em GLOB '????-??-??T??:??:??-03:00' AND datetime(criada_em) IS NOT NULL)),
  CHECK ((passo = 'resposta') = (resposta_id IS NOT NULL))  -- só o passo resposta aponta para uma resposta
);
CREATE INDEX idx_mensagem_porta ON mensagem (porta_id, passo);
CREATE INDEX idx_mensagem_fila ON mensagem (estado, agendada_para);
CREATE INDEX idx_mensagem_conta ON mensagem (conta_id, enviada_em);
CREATE INDEX idx_mensagem_resposta ON mensagem (resposta_id);

CREATE TABLE resposta (
  id INTEGER PRIMARY KEY,
  mensagem_id INTEGER REFERENCES mensagem (id) ON DELETE CASCADE,  -- a mensagem respondida, quando casou
  porta_id INTEGER REFERENCES porta (id) ON DELETE CASCADE,        -- o endereço de quem escreveu, quando casou
  conta_id INTEGER REFERENCES conta_envio (id),     -- a nossa conta que recebeu
  remetente TEXT CHECK (remetente IS NULL OR (remetente <> '' AND remetente = lower(trim(remetente, char(32, 9, 10, 13, 160)))
                        AND instr(remetente, ' ') = 0 AND instr(remetente, char(160)) = 0
                        AND substr(remetente, 1, 1) <> '@')),  -- normalizado como em nao_contatar
  referencia TEXT,                                  -- o Message-ID ou o id da plataforma da mensagem que chegou
  texto TEXT,
  recebida_em TEXT NOT NULL CHECK (recebida_em IS NULL OR (recebida_em GLOB '????-??-??T??:??:??-03:00' AND datetime(recebida_em) IS NOT NULL)),
  classe TEXT CHECK (classe IN ('interesse', 'pede_orcamento', 'reuniao', 'nao', 'fora', 'sair',
                                'sem_whatsapp', 'sim', 'devolvido')),
  classificado_por TEXT CHECK (classificado_por IN ('regra', 'modelo', 'pessoa')),
  tratada_em TEXT CHECK (tratada_em IS NULL OR (tratada_em GLOB '????-??-??T??:??:??-03:00' AND datetime(tratada_em) IS NOT NULL))
);
CREATE INDEX idx_resposta_mensagem ON resposta (mensagem_id);
CREATE INDEX idx_resposta_porta ON resposta (porta_id);
CREATE INDEX idx_resposta_recebida ON resposta (recebida_em);
CREATE UNIQUE INDEX idx_resposta_referencia ON resposta (referencia) WHERE referencia IS NOT NULL;
CREATE INDEX idx_resposta_remetente ON resposta (remetente) WHERE porta_id IS NULL AND mensagem_id IS NULL;

-- A resposta casada vem pela porta da mensagem ou por outra porta da mesma pessoa, nunca por uma porta de
-- outro dono (a pessoa que respondeu de outro e-mail dela continua sendo ela).
CREATE TRIGGER resposta_porta_da_mensagem BEFORE INSERT ON resposta
WHEN NEW.mensagem_id IS NOT NULL AND NEW.porta_id IS NOT NULL AND NOT EXISTS (
  SELECT 1 FROM mensagem m JOIN porta a ON a.id = m.porta_id JOIN porta b ON b.id = NEW.porta_id
  WHERE m.id = NEW.mensagem_id AND (a.id = b.id OR (a.pessoa_id IS NOT NULL AND a.pessoa_id = b.pessoa_id)))
BEGIN
  SELECT RAISE(ABORT, 'resposta: a porta nao e a da mensagem nem de outra porta da mesma pessoa');
END;
CREATE TRIGGER resposta_porta_da_mensagem_update BEFORE UPDATE OF mensagem_id, porta_id ON resposta
WHEN NEW.mensagem_id IS NOT NULL AND NEW.porta_id IS NOT NULL AND NOT EXISTS (
  SELECT 1 FROM mensagem m JOIN porta a ON a.id = m.porta_id JOIN porta b ON b.id = NEW.porta_id
  WHERE m.id = NEW.mensagem_id AND (a.id = b.id OR (a.pessoa_id IS NOT NULL AND a.pessoa_id = b.pessoa_id)))
BEGIN
  SELECT RAISE(ABORT, 'resposta: a porta nao e a da mensagem nem de outra porta da mesma pessoa');
END;

-- Apagar uma porta (sozinha ou pela cascata da pessoa) apaga a resposta que chegou sem casar e cujo
-- remetente é o endereço dessa porta, menos o "sair" que o caixa ainda não tratou (ele fica até virar hash
-- em nao_contatar). Apagar um perfil de Instagram apaga também o rastro do aquecimento com ele. O endereço
-- da porta e o remetente já estão normalizados (os dois CHECK), então a comparação é direta.
CREATE TRIGGER porta_apaga_resposta_solta AFTER DELETE ON porta
BEGIN
  DELETE FROM resposta
  WHERE porta_id IS NULL AND mensagem_id IS NULL AND remetente IS NOT NULL
    AND remetente = lower(OLD.endereco)
    AND NOT (classe IS 'sair' AND tratada_em IS NULL);
  DELETE FROM interacao_instagram WHERE OLD.canal = 'instagram' AND perfil = OLD.endereco;
END;

CREATE TABLE bloqueio (
  id INTEGER PRIMARY KEY,
  conta_id INTEGER NOT NULL REFERENCES conta_envio (id),
  sinal TEXT NOT NULL,                              -- o texto que a página mostrou
  inicio TEXT NOT NULL CHECK (inicio IS NULL OR (inicio GLOB '????-??-??T??:??:??-03:00' AND datetime(inicio) IS NOT NULL)),
  fim TEXT CHECK (fim IS NULL OR (fim GLOB '????-??-??T??:??:??-03:00' AND datetime(fim) IS NOT NULL)),  -- quando a pausa acaba
  acao TEXT NOT NULL CHECK (acao IN ('pausa_48h', 'teto_metade', 'aposentada', 'reserva_assumiu'))
);
CREATE INDEX idx_bloqueio_conta ON bloqueio (conta_id, inicio);

-- 5. Quem pediu para não ser contatado. Conferida antes de todo envio (contato/nao_contatar.py).

CREATE TABLE nao_contatar (
  chave_hash TEXT PRIMARY KEY CHECK (length(chave_hash) = 64),  -- sha256 em hexadecimal
  tipo TEXT NOT NULL CHECK (tipo IN ('endereco', 'pessoa')),
  canal TEXT,                                       -- o canal do endereço, quando tipo = endereco
  motivo TEXT NOT NULL CHECK (motivo IN ('pediu_sair', 'pediu_apagar', 'sem_resposta_90d')),
  origem TEXT,                                      -- resposta, formulario, manual
  em TEXT NOT NULL CHECK (em IS NULL OR (em GLOB '????-??-??T??:??:??-03:00' AND datetime(em) IS NOT NULL))
);

-- 6. Os eventos com custo: a varredura de um órgão e o aquecimento do Instagram.

CREATE TABLE varredura (
  id INTEGER PRIMARY KEY,
  cnpj_orgao TEXT NOT NULL REFERENCES orgao (cnpj) ON DELETE CASCADE,
  run_id TEXT REFERENCES runs (run_id),             -- a rodada do job varredura que fez esta busca
  gatilho TEXT NOT NULL CHECK (gatilho IN ('email_devolvido', 'sem_resposta', 'sem_decisor')),
  iniciada_em TEXT NOT NULL,
  terminada_em TEXT,
  passos TEXT,                                      -- JSON com a URL e o resultado de cada passo
  achados INTEGER NOT NULL DEFAULT 0,               -- portas novas que a busca gravou
  custo_usd REAL NOT NULL DEFAULT 0                 -- a parte do custo da rodada que coube a este órgão
);
CREATE INDEX idx_varredura_orgao ON varredura (cnpj_orgao, iniciada_em);

CREATE TABLE post_instagram (
  id INTEGER PRIMARY KEY,
  conta_id INTEGER NOT NULL REFERENCES conta_envio (id),
  imagem TEXT NOT NULL,                             -- caminho do PNG
  legenda TEXT,
  hashtags TEXT,                                    -- JSON com a lista
  agendado_para TEXT,
  publicado_em TEXT,
  url TEXT,
  curtidas INTEGER,
  comentarios INTEGER
);

-- O aquecimento do Instagram (3.9 na venda, 8.1 no partido): uma tabela de eventos para o que nós
-- fizemos e o que recebemos, e uma leitura por dia para a curva de seguidores.
CREATE TABLE interacao_instagram (
  id INTEGER PRIMARY KEY,
  conta_id INTEGER NOT NULL REFERENCES conta_envio (id),
  tipo TEXT NOT NULL CHECK (tipo IN ('seguiu', 'deixou_de_seguir', 'curtiu', 'comentou',
                                     'comentario_recebido', 'respondeu')),
  perfil TEXT NOT NULL,                             -- a outra conta, em minúsculas e sem @
  post_id INTEGER REFERENCES post_instagram (id) ON DELETE CASCADE,  -- o nosso post, no comentário recebido
  post_url TEXT,                                    -- o post da outra conta, na curtida e no comentário nosso
  texto TEXT,                                       -- o comentário, nosso ou recebido
  pai_id INTEGER REFERENCES interacao_instagram (id) ON DELETE CASCADE,  -- o comentário que esta resposta responde
  referencia TEXT,                                  -- o id do comentário na plataforma
  run_id TEXT REFERENCES runs (run_id),
  em TEXT NOT NULL CHECK (em IS NULL OR (em GLOB '????-??-??T??:??:??-03:00' AND datetime(em) IS NOT NULL)),
  CHECK ((tipo = 'respondeu') = (pai_id IS NOT NULL)),
  CHECK (tipo NOT IN ('curtiu', 'comentou') OR post_url IS NOT NULL)  -- a curtida e o comentário têm o post
);
CREATE INDEX idx_interacao_perfil ON interacao_instagram (conta_id, perfil, tipo, em);
CREATE INDEX idx_interacao_tipo_dia ON interacao_instagram (conta_id, tipo, em);
CREATE UNIQUE INDEX idx_interacao_referencia ON interacao_instagram (conta_id, referencia) WHERE referencia IS NOT NULL;
CREATE UNIQUE INDEX idx_interacao_uma_curtida ON interacao_instagram (conta_id, post_url) WHERE tipo = 'curtiu';
CREATE UNIQUE INDEX idx_interacao_uma_resposta ON interacao_instagram (pai_id) WHERE pai_id IS NOT NULL;

CREATE TABLE seguidores_dia (
  conta_id INTEGER NOT NULL REFERENCES conta_envio (id),
  dia TEXT NOT NULL CHECK (date(dia) IS dia),       -- 2026-11-18
  seguidores INTEGER NOT NULL CHECK (seguidores >= 0),
  seguindo INTEGER CHECK (seguindo >= 0),
  posts INTEGER CHECK (posts >= 0),
  lido_em TEXT NOT NULL CHECK (lido_em IS NULL OR (lido_em GLOB '????-??-??T??:??:??-03:00' AND datetime(lido_em) IS NOT NULL)),
  PRIMARY KEY (conta_id, dia)
);

-- 7. O próprio sistema: uma linha por rodada de job (engenharia 3.5 e A.9).

CREATE TABLE runs (
  id INTEGER PRIMARY KEY,
  job TEXT NOT NULL,
  run_id TEXT NOT NULL UNIQUE CHECK (length(run_id) = 32),  -- uuid4 em hexadecimal
  versao TEXT,                                      -- a tag instalada
  inicio TEXT NOT NULL CHECK (inicio IS NULL OR (inicio GLOB '????-??-??T??:??:??-03:00' AND datetime(inicio) IS NOT NULL)),
  fim TEXT CHECK (fim IS NULL OR (fim GLOB '????-??-??T??:??:??-03:00' AND datetime(fim) IS NOT NULL)),
  estado TEXT NOT NULL CHECK (estado IN ('rodando', 'ok', 'falhou', 'pausado')),
  itens INTEGER NOT NULL DEFAULT 0,
  modelo TEXT,
  tokens_entrada INTEGER NOT NULL DEFAULT 0,
  tokens_saida INTEGER NOT NULL DEFAULT 0,
  tokens_cache_lidos INTEGER NOT NULL DEFAULT 0,
  tokens_cache_escritos INTEGER NOT NULL DEFAULT 0,
  lote INTEGER NOT NULL DEFAULT 0 CHECK (lote IN (0, 1)),  -- 1 quando a chamada foi pelo lote (Batch API)
  custo_usd REAL NOT NULL DEFAULT 0,
  erro TEXT                                         -- traceback inteiro quando falhou
);
CREATE INDEX idx_runs_job ON runs (job, id);

-- 8. As visões: consultas prontas com nome de tabela. Não guardam dado, leem as tabelas acima.

-- heartbeat: o batimento de cada job, calculado de runs (engenharia 3.7).
CREATE VIEW heartbeat AS
SELECT
  r.job AS job,
  (SELECT valor FROM meta WHERE chave = 'instancia') AS instancia,
  (SELECT a.fim FROM runs a WHERE a.job = r.job AND a.estado = 'ok' ORDER BY a.id DESC LIMIT 1) AS ultima_ok,
  (SELECT a.fim FROM runs a WHERE a.job = r.job AND a.estado = 'falhou' ORDER BY a.id DESC LIMIT 1) AS ultima_falha,
  (SELECT COUNT(*) FROM runs a
    WHERE a.job = r.job AND a.estado = 'falhou'
      AND a.id > COALESCE((SELECT MAX(b.id) FROM runs b WHERE b.job = r.job AND b.estado = 'ok'), 0)
  ) AS falhas_seguidas
FROM runs r
GROUP BY r.job;

-- calendario_cidade: a semana de venda de cada cidade e a data em que o partido pode chegar nela (A.6.1).
-- A onda 1 começa na segunda-feira da semana da chave calendario.inicio_onda_1 de meta (gravada abaixo com
-- 30/11/2026, a data do roadmap; uma data que não é segunda vira a segunda daquela semana). A janela de
-- venda vai da segunda da onda até a sexta da oitava semana seguinte (60 dias), e o partido libera 90 dias
-- depois disso.
INSERT INTO meta (chave, valor) VALUES ('calendario.inicio_onda_1', '2026-11-30') ON CONFLICT (chave) DO NOTHING;

CREATE VIEW calendario_cidade AS
SELECT
  m.ibge, m.nome, m.uf, m.nota, m.onda,
  date(i.segunda, '+' || ((m.onda - 1) * 7) || ' days') AS semana_venda,
  date(i.segunda, '+' || ((m.onda - 1) * 7 + 60) || ' days') AS fim_janela,
  date(i.segunda, '+' || ((m.onda - 1) * 7 + 150) || ' days') AS liberado_partido_em
FROM municipio m
JOIN (SELECT date(valor, '-6 days', 'weekday 1') AS segunda FROM meta WHERE chave = 'calendario.inicio_onda_1') i
WHERE m.onda IS NOT NULL;

-- gargalo: quantas oportunidades pediram reunião ou visita em cada semana (A.5 e tarefa 7.2).
CREATE VIEW gargalo AS
SELECT
  date(substr(reuniao_pedida_em, 1, 10), '-6 days', 'weekday 1') AS semana,
  COUNT(DISTINCT COALESCE(cnpj_orgao, ibge)) AS oportunidades_quentes   -- um órgão com dois produtos conta uma vez
FROM oportunidade
WHERE reuniao_pedida_em IS NOT NULL
GROUP BY semana;

-- destino: cada porta com o dono resolvido, o órgão, a cidade e a UF, numa linha só.
CREATE VIEW destino AS
SELECT
  t.id AS porta_id, t.canal, t.endereco, t.setor, t.origem, t.ordem, t.estado AS porta_estado,
  t.pessoa_id, p.nome AS pessoa_nome, p.cargo, p.papel_publico, p.cargo_ate,
  COALESCE(t.cnpj_orgao, p.cnpj_orgao) AS cnpj_orgao, o.razao AS orgao_razao, o.tipo AS orgao_tipo,
  COALESCE(o.ibge, p.ibge) AS ibge, mu.nome AS cidade, mu.uf
FROM porta t
LEFT JOIN pessoa p ON p.id = t.pessoa_id
LEFT JOIN orgao o ON o.cnpj = COALESCE(t.cnpj_orgao, p.cnpj_orgao)
LEFT JOIN municipio mu ON mu.ibge = COALESCE(o.ibge, p.ibge);
