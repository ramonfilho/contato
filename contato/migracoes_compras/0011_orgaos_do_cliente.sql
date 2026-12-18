-- Migração 0011 do banco do piloto de compras de Contagem (18/12/2026): a lista de órgãos do cliente passa do arquivo de
-- configuração para o banco, e a rotina da noite acha sozinha o órgão municipal que faltava.
-- AVISO DE NÚMERO: a 0010 é a do custo de IA (já no ar). As PRs 174, 177 e 179 renumeram depois desta: 0012, 0013 e 0014.
--
-- Critério do Ramon, 18/12/2026, que substitui o "23- ok." para Câmara, previdência e órgãos de fora: "se existe alguma relação do setor
-- de compras com o órgão, seja qual for, ou seja, se o dinheiro sai da prefeitura para um órgão e existe qualquer arquivo, processo ou
-- contrato que mencione isso, deve estar no sistema. Sem falta." E: "Tem que ter mecanismo que atualiza a lista automaticamente."
-- Entrada: a lista de 25 órgãos do "23- ok." (que morava em instancias/compras.toml), mais a Câmara, o IPREVICON e os quatro fundos de
-- previdência, que o critério novo põe dentro.
-- O que acontece: o leitor das compras (a leitura do município inteiro, todo dia às 03:30) grava, para cada compra de órgão que
-- não está na lista, a linha em compra_de_orgao_fora_da_lista. No fim da leitura a função do banco decide por órgão: o que o portal
-- declara como municipal entra como 'incluido' (a relação de compras é a própria compra no município), o de Estado ou da União só
-- entra com PROVA guardada na própria linha (contrato do cliente que paga o órgão, ou compra do órgão que cita a prefeitura), e sem
-- prova fica em 'duvida' com o texto das compras. A rotina também registra, a cada rodada, os órgãos que só existem no arquivo do
-- Tribunal de Contas (sem CNPJ), que a cópia dos contratos já lê pela cidade.
-- Saída: orgao_do_cliente (a lista, com data, motivo e prova de cada entrada) e rodada_de_orgaos (o registro de cada rodada).
-- Nada é apagado: o usuário do piloto não tem DELETE, e o órgão que sai da lista muda de situação, com motivo.
CREATE TABLE orgao_do_cliente (
    cnpj TEXT PRIMARY KEY CHECK (cnpj ~ '^[0-9]{14}$'),
    nome TEXT,                                   -- o nome que o portal ou o cadastro traz
    situacao TEXT NOT NULL CHECK (situacao IN ('incluido', 'excecao', 'duvida')),
    motivo TEXT NOT NULL,                        -- por que está nesta situação (a frase da decisão, ou a regra que a rotina aplicou)
    prova TEXT,                                  -- o documento ou a linha que mostra o dinheiro da prefeitura indo para o órgão
    origem TEXT NOT NULL CHECK (origem IN ('semente', 'rotina', 'pessoa')),
    esfera TEXT,                                 -- como o portal classifica: M municipal, E estadual, F federal, D distrital
    poder TEXT,                                  -- como o portal classifica: E executivo, L legislativo, J judiciário, N não se aplica
    decidido_em TEXT NOT NULL,                   -- AAAA-MM-DD em que o órgão entrou nesta situação
    visto_em TEXT,                               -- AAAA-MM-DD da última rodada que viu compra dele no município
    compras_no_municipio INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX orgao_do_cliente_situacao ON orgao_do_cliente (situacao);

-- A compra que um órgão de fora da lista publicou com unidade no município. É o texto que a pessoa lê para decidir a dúvida.
CREATE TABLE compra_de_orgao_fora_da_lista (
    chave_origem TEXT PRIMARY KEY,               -- o número de controle da compra no portal
    cnpj_orgao TEXT NOT NULL,
    orgao TEXT,
    esfera TEXT,
    poder TEXT,
    unidade TEXT,
    objeto TEXT,                                 -- o texto da compra, cortado em 600 caracteres
    modalidade_nome TEXT,
    publicada_em TEXT,
    link_do_portal TEXT,
    visto_em TEXT NOT NULL                       -- AAAA-MM-DD da rodada que leu a compra
);
CREATE INDEX compra_de_orgao_fora_da_lista_cnpj ON compra_de_orgao_fora_da_lista (cnpj_orgao);

-- Uma linha por vez que a rotina classificou os órgãos: o que ela incluiu sozinha e o que ficou em dúvida.
CREATE TABLE rodada_de_orgaos (
    id BIGSERIAL PRIMARY KEY,
    ciclo TEXT NOT NULL,                         -- o dia (AAAA-MM-DD) da leitura
    feita_em TEXT NOT NULL,
    orgaos_vistos INTEGER NOT NULL,              -- órgãos de fora da lista com compra no município
    incluidos INTEGER NOT NULL,                  -- quantos a rodada incluiu
    em_duvida INTEGER NOT NULL,                  -- quantos estão em dúvida depois da rodada
    detalhe TEXT NOT NULL                        -- JSON: os CNPJs incluídos e os que entraram em dúvida nesta rodada
);

INSERT INTO orgao_do_cliente (cnpj, nome, situacao, motivo, origem, decidido_em) VALUES
    ('18715508000131', 'MUNICIPIO DE CONTAGEM', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18'),
    ('18715508000212', 'MUNICIPIO DE CONTAGEM', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18'),
    ('55645676000124', 'AUTARQUIA MUNICIPAL DE PARQUES E PRACAS DE CONTAGEM -PARC', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18'),
    ('08435854000102', 'AUTARQUIA MUNICIPAL DE TRANSITO E TRANSPORTE DE CONTAGEM - TRANSCON', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18'),
    ('16694465000120', 'FUNEC', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18'),
    ('16937362000143', 'FUNDO DA PROCURADORIA GERAL DO MUNICIPIO DE CONTAGEM', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18'),
    ('34623198000181', 'FUNDO DO TRABALHO DE CONTAGEM', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18'),
    ('19105716000181', 'FUNDO MUNICIPAL DA CRIANCA E DO ADOLESCENTE DE CONTAGEM', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18'),
    ('15022337000177', 'FUNDO MUNICIPAL DE ASSISTENCIA SOCIAL', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18'),
    ('28939667000173', 'FUNDO MUNICIPAL DE AUXILIO DE TRANSPORTE ESTUDANTIL', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18'),
    ('28707309000135', 'FUNDO MUNICIPAL DE CONTROLE INTERNO - FMCI', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18'),
    ('52675877000186', 'FUNDO MUNICIPAL DE DEFESA SOCIAL DE CONTAGEM - FMDS CONTAGEM', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18'),
    ('31846404000124', 'FUNDO MUNICIPAL DE DESENVOLVIMENTO ECONOMICO - FDC', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18'),
    ('58339062000102', 'FUNDO MUNICIPAL DE DESENVOLVIMENTO URBANO - FMDU', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18'),
    ('34937886000116', 'FUNDO MUNICIPAL DE EDUCACAO - FME', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18'),
    ('43718115000129', 'FUNDO MUNICIPAL DE ESPORTES - FME', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18'),
    ('19180316000130', 'FUNDO MUNICIPAL DE HABITACAO DE INTERESSE SOCIAL - FUMHIS', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18'),
    ('18767094000194', 'FUNDO MUNICIPAL DE MEIO AMBIENTE', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18'),
    ('44165203000103', 'FUNDO MUNICIPAL DE PROTECAO E DEFESA DO CONSUMIDOR - FMPDC', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18'),
    ('31747151000131', 'FUNDO MUNICIPAL DE SANEAMENTO BASICO - FMSA', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18'),
    ('14237130000157', 'FUNDO MUNICIPAL DE SAUDE', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18'),
    ('41839487000188', 'FUNDO MUNICIPAL DE SEGURANCA ALIMENTAR E NUTRICIONAL', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18'),
    ('18465249000138', 'FUNDO MUNICIPAL DE TRABALHO E RENDA SOLIDARIA', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18'),
    ('39747213000117', 'FUNDO MUNICIPAL DE TURISMO DE CONTAGEM - FUNTURC', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18'),
    ('18965790000105', 'FUNDO MUNICIPAL DO IDOSO', 'incluido', 'decisão do Ramon em 18/12/2026, "23- ok." (registro de decisões, entrada 1091): a Prefeitura, os fundos, as secretarias e as duas autarquias entram', 'semente', '2026-12-18');

INSERT INTO orgao_do_cliente (cnpj, nome, situacao, motivo, origem, esfera, poder, decidido_em, prova) VALUES
    ('18561209000190', 'CAMARA MUNICIPAL DE CONTAGEM', 'incluido',
     'entra pelo critério do Ramon de 18/12/2026: o dinheiro sai da prefeitura para a Câmara e existe contrato dela (17 no portal federal e 140 no arquivo do Tribunal de Contas)', 'semente', 'M', 'L', '2026-12-18',
     'contratos da Câmara nas duas fontes (pncp e tce_mg). O documento do repasse da prefeitura ainda precisa ser anexado a esta linha.'),
    ('66108837000167', 'IPREVICON (autarquia municipal de previdência)', 'incluido',
     'entra pelo critério do Ramon de 18/12/2026: previdência municipal, com contrato só no arquivo do Tribunal de Contas (fonte tce_mg, sem CNPJ)', 'semente', 'M', 'E', '2026-12-18',
     '5 contratos do IPREVICON no arquivo do Tribunal de Contas de Minas (fonte tce_mg), lidos pela cidade porque vêm sem CNPJ'),
    ('14425687000111', NULL, 'incluido',
     'entra pelo critério do Ramon de 18/12/2026: fundo de previdência do município', 'semente', NULL, NULL, '2026-12-18',
     '9 contratos do Fundo de Previdência de Contagem no arquivo do Tribunal de Contas (fonte tce_mg), sem CNPJ, para os quatro fundos juntos'),
    ('14425666000104', NULL, 'incluido',
     'entra pelo critério do Ramon de 18/12/2026: fundo de previdência do município', 'semente', NULL, NULL, '2026-12-18', NULL),
    ('10584543000157', NULL, 'incluido',
     'entra pelo critério do Ramon de 18/12/2026: fundo de previdência do município', 'semente', NULL, NULL, '2026-12-18', NULL),
    ('21120498000104', NULL, 'incluido',
     'entra pelo critério do Ramon de 18/12/2026: fundo de previdência do município', 'semente', NULL, NULL, '2026-12-18', NULL);

-- A trava do leitor (18/12/2026): a função dos leitores só roda uma rodada por vez. Em 18/12 o aws cli repetiu uma chamada
-- que passou do tempo de leitura dele e a leitura dos documentos rodou três vezes ao mesmo tempo. A conta não deixa reservar
-- uma execução só (o limite de 10 execuções já é o mínimo livre), então a trava mora aqui. A linha vence sozinha em `ate`,
-- e assim uma rodada que caiu não prende a próxima. Ninguém apaga linha: soltar é pôr `ate` no passado.
CREATE TABLE trava_do_leitor (
    nome TEXT PRIMARY KEY CHECK (nome ~ '^[a-z_]{1,40}$'),
    dono TEXT NOT NULL,
    desde TIMESTAMPTZ NOT NULL DEFAULT now(),
    ate TIMESTAMPTZ NOT NULL
);
