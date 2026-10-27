-- 0001_init.sql: esquema inicial dos sistemas de contato. Vale igual para venda.db e partido.db
-- (engenharia 3.1: código igual, dado separado). As tabelas schema_version e meta são do db.py.
--
-- Fontes, lidas em 22/10/2026:
--   prospeccao_desenho_2026-10-19.md, seções 5.1 (base), 5.2 e 13.6 (partido)
--   sistemas_contato_desenho_2026-10-21.md, seção 9 (contas, canais, mensagem, resposta,
--     bloqueio, ligação) e ajustes A.1 (porta), A.2 (varredura), A.5 (gargalo),
--     A.6 (calendario_cidade, pessoa.papel_publico, pessoa.liberado_em), A.7 (post_instagram),
--     A.9 (runs com cache e lote), A.10 (onda), A.11 (uf, onda_estado)
--   sistemas_engenharia_2026-10-21.md, seções 3.3 (chave_envio), 3.4 (fila_envio),
--     3.5 (runs) e 3.7 (heartbeat)
-- Toda data e hora é texto ISO 8601 com fuso. Nenhuma coluna de CPF, título de eleitor ou doação.
-- As tabelas lideranca, contato_partido e canal_lideranca de 19/10 não entram: o desenho de 21/10
-- as substitui por pessoa, mensagem e canal_pessoa nos dois bancos.

-- Base (5.1 de 19/10), com uf em municipio, orgao e pessoa (A.11).
CREATE TABLE municipio (
  ibge TEXT PRIMARY KEY,           -- 7 dígitos, da API de localidades do IBGE
  nome TEXT NOT NULL,
  uf TEXT NOT NULL,
  sg_ue_tse TEXT,                  -- código do TSE, casado pelo nome sem acento
  cnpj_prefeitura TEXT,            -- do Siconfi /entes
  populacao INTEGER,
  regiao_imediata TEXT,
  pncp_ativo_2026 INTEGER,         -- 1 quando há registro no ano
  dist_bh_km REAL,
  atualizado_em TEXT
);

CREATE TABLE orgao (
  cnpj TEXT PRIMARY KEY,
  ibge TEXT REFERENCES municipio(ibge),
  uf TEXT NOT NULL,
  tipo TEXT,                       -- prefeitura, fundo_saude, fundo_assistencia, camara, saae, consorcio
  razao TEXT,
  codigo_unidade_pncp TEXT,        -- Uberlândia publica por unidade diferente do CNPJ do Siconfi
  telefone TEXT, email TEXT,       -- do órgão, nunca de pessoa
  fonte_contato TEXT,              -- receita_2026-10, sapl, portal
  erp_fornecedor TEXT,             -- quem vende o sistema de gestão, pelo contrato
  atualizado_em TEXT
);

CREATE TABLE produto (
  id TEXT PRIMARY KEY,             -- chatbot, transitolandia
  termos TEXT,                     -- JSON com as frases da busca
  termos_fora TEXT,                -- JSON com o que derruba o núcleo
  preco_ano1_min REAL, preco_ano1_max REAL,
  cabe_dispensa INTEGER
);

CREATE TABLE compra (
  controle_pncp TEXT PRIMARY KEY,
  tipo TEXT,                       -- edital, contrato, ata, pca_item
  cnpj_orgao TEXT, ibge TEXT,
  objeto TEXT, modalidade TEXT, amparo TEXT, modo_disputa TEXT,
  valor_estimado REAL, valor_global REAL,
  publicado_em TEXT, encerra_proposta_em TEXT, vigencia_fim TEXT,
  fornecedor_ni TEXT, fornecedor_nome TEXT,
  plataforma TEXT, link_origem TEXT,
  srp INTEGER, adesao_permitida INTEGER,
  produto_id TEXT, classe TEXT,    -- nucleo, item, ruido
  classificado_por TEXT,           -- regra ou modelo
  lido_em TEXT
);

CREATE TABLE situacao (
  cnpj_orgao TEXT NOT NULL, produto_id TEXT NOT NULL,
  estado TEXT,                     -- tem, vence, licitando, acabou, sem_evidencia
  prova TEXT,                      -- controle_pncp que sustenta o estado
  fornecedor_atual TEXT, vigencia_fim TEXT,
  nota REAL, nota_detalhe TEXT,    -- JSON com cada ponto somado
  atualizado_em TEXT,
  PRIMARY KEY (cnpj_orgao, produto_id)
);

CREATE TABLE pessoa (
  id INTEGER PRIMARY KEY,
  cnpj_orgao TEXT,
  uf TEXT,
  nome TEXT NOT NULL, cargo TEXT, pasta TEXT,
  papel_publico TEXT,              -- A.6: prefeito, vice, secretario, diretor, vereador, nao_eleito, suplente, lideranca
  liberado_em TEXT,                -- A.6: só no partido, a data em que o quem_quando liberou a pessoa
  fonte TEXT, url_fonte TEXT, data_ato TEXT,
  base_legal TEXT,                 -- legitimo_interesse_LIA_v1
  saiu INTEGER NOT NULL DEFAULT 0, saiu_em TEXT
);                                 -- sem CPF, sem título de eleitor, sem telefone pessoal

CREATE TABLE oportunidade (
  id INTEGER PRIMARY KEY,
  cnpj_orgao TEXT, produto_id TEXT,
  etapa TEXT,                      -- fila, contato, interesse, pediu_orcamento, cotacao_enviada,
                                   -- dispensa_aberta, proposta_enviada, ganhou, perdeu, fora
  caminho TEXT,                    -- dispensa_sem_disputa, dispensa_com_disputa, adesao, pregao
  valor REAL, prazo TEXT,
  humano TEXT,                     -- quem segura o passo seguinte
  motivo TEXT, atualizado_em TEXT
);

CREATE TABLE contato (
  id INTEGER PRIMARY KEY,
  oportunidade_id INTEGER, pessoa_id INTEGER,
  canal TEXT,                      -- email, telefone, visita, esic
  direcao TEXT,                    -- saida, entrada
  arquivo TEXT, aprovado_por TEXT, enviado_em TEXT,
  resposta_classe TEXT,            -- interesse, pede_orcamento, nao, fora, sair
  proximo_passo TEXT, quando TEXT
);

CREATE TABLE proposta (
  id INTEGER PRIMARY KEY,
  oportunidade_id INTEGER, controle_pncp TEXT,
  plataforma TEXT, link TEXT, encerra_em TEXT,
  valor REAL, pacote TEXT,         -- pasta com orçamento, declarações e certidões
  estado TEXT                      -- pacote_pronto, enviada_por_humano, perdida_prazo, empenhado
);

CREATE TABLE descadastro (
  chave_hash TEXT PRIMARY KEY,     -- hash do e-mail ou telefone, conferido antes de todo envio
  em TEXT, origem TEXT
);

CREATE TABLE documento_empresa (
  tipo TEXT PRIMARY KEY,           -- cnd_federal, fgts, cndt, estadual, municipal, contrato_social, atestado
  validade TEXT, arquivo TEXT
);

CREATE TABLE plataforma (
  nome TEXT PRIMARY KEY, nome_pncp TEXT, url TEXT,
  cadastro_feito INTEGER, custo_fornecedor TEXT, observacao TEXT
);

CREATE TABLE ata (
  controle_pncp_ata TEXT PRIMARY KEY,
  cnpj_gerenciador TEXT, objeto TEXT, fornecedor_ni TEXT,
  vigencia_inicio TEXT, vigencia_fim TEXT, adesao_permitida INTEGER,
  produto_id TEXT
);

CREATE TABLE emenda (
  id INTEGER PRIMARY KEY,
  ibge TEXT, cnpj_beneficiario TEXT, autor TEXT,
  tipo TEXT, ano INTEGER, valor REAL, fonte TEXT
);

CREATE TABLE marca (
  fonte TEXT PRIMARY KEY,          -- última data e página lidas de cada coletor
  ultima_data TEXT, ultima_pagina INTEGER
);

-- Seção 9 de 21/10: contas, canais por pessoa, mensagem, resposta, bloqueio e ligação.
CREATE TABLE conta_envio (
  id INTEGER PRIMARY KEY,
  canal TEXT NOT NULL,             -- email, instagram, facebook, whatsapp, linkedin, telefone
  identificador TEXT,              -- usuário, e-mail ou número, sem senha
  papel TEXT,                      -- envia, le, reserva
  perfil_navegador TEXT,           -- pasta do perfil persistente
  pessoa_dona TEXT,                -- no partido, a pessoa do partido dona da conta
  teto_dia INTEGER, intervalo_min_s INTEGER, intervalo_max_s INTEGER,
  enviadas_hoje INTEGER NOT NULL DEFAULT 0, dia TEXT,
  estado TEXT NOT NULL DEFAULT 'ativa',  -- ativa, pausada, aposentada
  bloqueada_ate TEXT, bloqueios_30d INTEGER NOT NULL DEFAULT 0,
  aquecimento_inicio TEXT          -- A.7: data em que a conta começou a enviar
);

CREATE TABLE canal_pessoa (
  id INTEGER PRIMARY KEY,
  pessoa_id INTEGER NOT NULL,
  plataforma TEXT NOT NULL,        -- email, instagram, facebook, whatsapp, linkedin, telefone
  endereco TEXT NOT NULL,
  origem TEXT,                     -- receita, pncp, site_prefeitura, sapl, tse_2024, busca_instagram,
                                   -- varredura, indicacao_com_sim, a_propria_pessoa
  fonte_url TEXT, lido_em TEXT,
  eliminar_em TEXT                 -- preenchido só no partido (prazo de guarda)
);

CREATE TABLE mensagem (
  id INTEGER PRIMARY KEY,
  chave_envio TEXT NOT NULL UNIQUE,  -- engenharia 3.3: sha256(instancia, pessoa_id, canal, passo)
  oportunidade_id INTEGER, pessoa_id INTEGER NOT NULL, canal_pessoa_id INTEGER,
  conta_id INTEGER,
  canal TEXT NOT NULL,
  passo TEXT NOT NULL,             -- passo do roteiro: primeira, cobranca_1, cobranca_2, resposta
  texto TEXT, gerado_por TEXT,     -- modelo ou molde
  checado_em TEXT,
  estado TEXT NOT NULL DEFAULT 'fila',  -- fila, enviando, enviada, falhou
  agendada_para TEXT, enviando_em TEXT, enviada_em TEXT,
  conferida INTEGER NOT NULL DEFAULT 0,  -- 1 quando a bolha ou o tique foi visto
  referencia TEXT,                 -- id da thread, do chat ou Message-ID
  erro TEXT,
  criada_em TEXT NOT NULL,
  eliminar_em TEXT                 -- só no partido
);
CREATE INDEX idx_mensagem_estado ON mensagem (estado, enviando_em);

-- Engenharia 3.4: fila com nova tentativa (5, 30 e 120 minutos, 3 tentativas) e classe de erro.
CREATE TABLE fila_envio (
  id INTEGER PRIMARY KEY,
  chave_envio TEXT NOT NULL UNIQUE,
  mensagem_id INTEGER NOT NULL,
  canal TEXT NOT NULL,
  tentativas INTEGER NOT NULL DEFAULT 0,
  proxima_em TEXT,
  ultimo_erro TEXT,
  classe_erro TEXT,                -- passageiro, permanente
  criada_em TEXT NOT NULL
);
CREATE INDEX idx_fila_envio_proxima ON fila_envio (proxima_em);

CREATE TABLE resposta (
  id INTEGER PRIMARY KEY,
  mensagem_id INTEGER, canal TEXT, conta_id INTEGER,
  texto TEXT, recebida_em TEXT,
  classe TEXT,                     -- interesse, pede_orcamento, reuniao, nao, fora, sair, sem_whatsapp
  classificado_por TEXT, tratada_em TEXT,
  eliminar_em TEXT                 -- só no partido
);

CREATE TABLE bloqueio (
  id INTEGER PRIMARY KEY,
  conta_id INTEGER, canal TEXT,
  sinal TEXT,                      -- o texto que a página mostrou
  inicio TEXT, fim TEXT,
  acao TEXT                        -- pausa_48h, teto_metade, aposentada, reserva_assumiu
);

CREATE TABLE ligacao (
  id INTEGER PRIMARY KEY,
  pessoa_id INTEGER, quem TEXT,    -- quem liga: ele na venda, pessoa do partido no partido
  listada_em TEXT, resultado TEXT, proximo_passo TEXT, quando TEXT
);

-- A.1: cada órgão é um conjunto de portas, tentadas uma por vez, canal de equipe antes do pessoal.
CREATE TABLE porta (
  id INTEGER PRIMARY KEY,
  orgao_id TEXT NOT NULL,          -- cnpj do órgão
  pessoa_id INTEGER,               -- nulo quando a porta é de equipe (atendimento, ouvidoria, licitação)
  canal TEXT NOT NULL,
  endereco TEXT NOT NULL,
  origem TEXT, fonte_url TEXT, lido_em TEXT,
  ordem INTEGER NOT NULL,
  estado TEXT NOT NULL DEFAULT 'por_tentar',  -- por_tentar, tentada, falhou, respondeu, desatualizada
  tentada_em TEXT, falhou_motivo TEXT
);
CREATE INDEX idx_porta_orgao ON porta (orgao_id, estado, ordem);

-- A.2: varredura de contatos por órgão, passo a passo, com URL e hora de cada passo.
CREATE TABLE varredura (
  id INTEGER PRIMARY KEY,
  orgao_id TEXT NOT NULL,
  gatilho TEXT,                    -- email_devolvido, sem_resposta, sem_decisor
  iniciada_em TEXT, terminada_em TEXT,
  passos TEXT,                     -- JSON com a URL e o resultado de cada passo
  achados INTEGER NOT NULL DEFAULT 0,
  custo_usd REAL NOT NULL DEFAULT 0
);

-- A.5: medidas de gargalo lidas pelo guarda às 07:00.
CREATE TABLE gargalo (
  id INTEGER PRIMARY KEY,
  sistema TEXT NOT NULL, medida TEXT NOT NULL,
  valor REAL, teto REAL,
  medido_em TEXT, avisado_em TEXT
);

-- A.6: calendário público das cidades, calculado pela mesma função nos dois bancos.
CREATE TABLE calendario_cidade (
  codigo_ibge TEXT PRIMARY KEY,
  nome TEXT, nota REAL, onda INTEGER,
  semana_venda TEXT, fim_janela TEXT, liberado_partido_em TEXT
);

-- A.7: aquecimento do Instagram com posts agendados.
CREATE TABLE post_instagram (
  id INTEGER PRIMARY KEY,
  conta_id INTEGER, imagem TEXT, legenda TEXT,
  agendado_para TEXT, publicado_em TEXT, url TEXT
);

-- A.10: a onda da semana (10 cidades) e o resultado da visita.
CREATE TABLE onda (
  semana TEXT NOT NULL, codigo_ibge TEXT NOT NULL,
  nota REAL, motivo TEXT, visita_em TEXT, resultado TEXT,
  PRIMARY KEY (semana, codigo_ibge)
);

-- A.11: ordem dos estados, Minas primeiro.
CREATE TABLE onda_estado (
  uf TEXT PRIMARY KEY, ordem INTEGER, aberta_em TEXT, horas_gastas REAL
);

-- Partido (5.2 e 13.6 de 19/10): quem pediu para sair, o órgão partidário, a força local e a comissão.
CREATE TABLE nao_contatar (
  chave_hash TEXT PRIMARY KEY,     -- hash do nome de urna e do município, mais o link quando houver
  em TEXT, canal TEXT,
  motivo TEXT                      -- pediu_sair, pediu_apagar, sem_resposta_90d
);

CREATE TABLE orgao_partidario (
  id INTEGER PRIMARY KEY,
  partido TEXT NOT NULL, ibge TEXT NOT NULL,
  tipo TEXT,                       -- provisorio, definitivo
  vigencia_inicio TEXT, vigencia_fim TEXT, situacao TEXT,
  email_orgao TEXT, telefone_orgao TEXT  -- do órgão, sem título eleitoral de membro
);

CREATE TABLE forca_local (
  ibge TEXT PRIMARY KEY,
  filiados_dc INTEGER,             -- agregado do perfil de filiação, sem nome
  orgao_dc_vigente INTEGER, partidos_com_orgao INTEGER,
  nota REAL, atualizado_em TEXT
);

CREATE TABLE comissao (
  ibge TEXT PRIMARY KEY,
  etapa TEXT,                      -- sem_orgao, conversa, documentos, designada, anotada_sgip
  vigencia_fim TEXT, observacao TEXT
);

-- Engenharia 3.5 e A.9: uma linha por rodada de job, com custo e versão do pacote.
CREATE TABLE runs (
  id INTEGER PRIMARY KEY,
  instancia TEXT NOT NULL,
  job TEXT NOT NULL,
  run_id TEXT NOT NULL UNIQUE,
  versao TEXT,                     -- a tag instalada
  inicio TEXT NOT NULL, fim TEXT,
  estado TEXT,                     -- rodando, ok, falhou, pausado
  itens INTEGER NOT NULL DEFAULT 0,
  modelo TEXT,
  tokens_entrada INTEGER NOT NULL DEFAULT 0, tokens_saida INTEGER NOT NULL DEFAULT 0,
  tokens_cache_lidos INTEGER NOT NULL DEFAULT 0, tokens_cache_escritos INTEGER NOT NULL DEFAULT 0,
  lote INTEGER NOT NULL DEFAULT 0, -- 1 quando a chamada foi pelo lote (Batch API)
  custo_usd REAL NOT NULL DEFAULT 0,
  erro TEXT                        -- traceback inteiro quando falhou
);

-- Engenharia 3.7: batimento por job, lido pelo guarda às 07:00 (falha dupla e silêncio).
CREATE TABLE heartbeat (
  job TEXT NOT NULL,
  instancia TEXT NOT NULL,
  ultima_ok TEXT,
  ultima_falha TEXT,
  falhas_seguidas INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (job, instancia)
);
