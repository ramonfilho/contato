-- 0006_publicacao.sql: a tabela única das publicações e o registro de leitura (08/12/2026).
-- A tabela publicacao guarda uma linha por compra, contrato ou ata de registro de preços, de qualquer fonte e de
-- qualquer assunto (decisão do Ramon de 08/12/2026, "1- Sim, tudo"). A chave é o par fonte e chave_origem, porque só
-- o PNCP tem número de controle e as outras fontes têm a chave delas. A coluna etapa diz o que a linha é.
-- A tabela leitura_fonte é o registro de leitura (decisão de 08/12/2026, "3- sim, o banco registra"): por fonte, por
-- lista e por pedaço lido, ela guarda quantas publicações a fonte disse ter, quantas o banco tinha gravado e quando a
-- leitura aconteceu. O pedaço do PNCP é um dia. É dela que o leitor tira o dia que ficou abaixo do mínimo e relê.
-- A migração só acrescenta. A tabela compra continua como está, e o leitor grava as duas em paralelo até ela sair.
-- As colunas de fornecedor, de vigência, de valor final, de adesão e do endereço do documento nascem vazias na compra
-- do PNCP, porque a lista de compras não traz esses campos. Quem enche é o leitor da lista de contratos e o da lista
-- de atas, que ainda não existem. A marca de produto e a consulta dos estados também ficam para os passos seguintes.
-- Sem chave estrangeira, como na compra: a fonte publica de qualquer órgão do Brasil, e a ligação com orgao e
-- municipio é por valor (LEFT JOIN). Vale igual para o banco venda e o banco partido.

CREATE TABLE publicacao (
  fonte TEXT NOT NULL CHECK (fonte ~ '^[a-z][a-z0-9_]*$'),   -- de onde a linha veio (pncp é o Portal Nacional de Contratações Públicas)
  chave_origem TEXT NOT NULL CHECK (chave_origem <> ''),      -- a chave da publicação dentro da fonte (no PNCP, o número de controle)
  etapa TEXT NOT NULL CHECK (etapa IN ('compra', 'contrato', 'ata')),  -- o que a linha é: a compra aberta, o contrato assinado ou a ata de registro de preços
  cnpj_orgao TEXT,                                  -- o CNPJ do órgão como a fonte escreveu, sem chave estrangeira
  orgao TEXT,                                       -- o nome do órgão na fonte
  esfera TEXT,                                      -- a esfera do órgão como a fonte escreveu (no PNCP: F, E, M, D ou N)
  poder TEXT,                                       -- o poder do órgão como a fonte escreveu (no PNCP: E, L, J ou N)
  unidade_codigo TEXT,                              -- o código da unidade do órgão que publicou
  unidade TEXT,                                     -- o nome da unidade do órgão que publicou
  uf TEXT,                                          -- a UF da unidade que publicou
  ibge TEXT,                                        -- o código IBGE da cidade da unidade que publicou
  municipio TEXT,                                   -- o nome da cidade da unidade que publicou
  processo TEXT,                                    -- o número do processo no órgão
  modalidade INTEGER,                               -- o código da modalidade na fonte (no PNCP, 8 é dispensa)
  modalidade_nome TEXT,                             -- o nome da modalidade como a fonte escreveu
  modo_disputa TEXT,                                -- o modo de disputa como a fonte escreveu
  amparo_legal TEXT,                                -- a base legal da contratação como a fonte escreveu
  registro_preco INTEGER CHECK (registro_preco IS NULL OR registro_preco IN (0, 1)),  -- 1 quando é registro de preços
  permite_adesao INTEGER CHECK (permite_adesao IS NULL OR permite_adesao IN (0, 1)),  -- 1 quando outro órgão pode aderir à ata, nulo quando a fonte não diz
  objeto TEXT,                                      -- o objeto da contratação
  valor_estimado DOUBLE PRECISION CHECK (valor_estimado IS NULL OR valor_estimado >= 0),  -- o valor estimado, em reais
  valor_final DOUBLE PRECISION CHECK (valor_final IS NULL OR valor_final >= 0),          -- o valor fechado (homologado, do contrato ou da ata), em reais
  fornecedor_cnpj TEXT CHECK (fornecedor_cnpj IS NULL OR fornecedor_cnpj ~ '^[0-9A-Z]{12}[0-9]{2}$'),  -- o CNPJ de quem foi contratado
  fornecedor TEXT CHECK (fornecedor IS NULL OR fornecedor_cnpj IS NOT NULL),  -- o nome de quem foi contratado, que só entra junto com o CNPJ
  assinada_em TEXT CHECK (assinada_em IS NULL OR contato_data_valida(assinada_em)),          -- a data da assinatura do contrato ou da ata
  vigencia_inicio TEXT CHECK (vigencia_inicio IS NULL OR contato_data_valida(vigencia_inicio)),  -- o primeiro dia da vigência
  vigencia_fim TEXT CHECK (vigencia_fim IS NULL OR contato_data_valida(vigencia_fim)),          -- o último dia da vigência
  situacao TEXT,                                    -- a situação como a fonte escreveu
  cancelada INTEGER NOT NULL DEFAULT 0 CHECK (cancelada IN (0, 1)),  -- 1 quando a fonte diz que foi revogada ou anulada
  publicada_em TEXT CHECK (publicada_em IS NULL OR contato_hora_valida(publicada_em)),  -- quando entrou na fonte
  abre_em TEXT CHECK (abre_em IS NULL OR contato_hora_valida(abre_em)),                -- quando começa a aceitar proposta
  encerra_em TEXT CHECK (encerra_em IS NULL OR contato_hora_valida(encerra_em)),        -- quando para de aceitar proposta
  plataforma TEXT,                                  -- o sistema que publicou a contratação na fonte
  link_origem TEXT,                                 -- o endereço da publicação no sistema onde o órgão publicou
  documento_url TEXT,                               -- o endereço do PDF do edital, do contrato ou da ata, sem baixar o arquivo
  lido_em TEXT NOT NULL CHECK (contato_hora_valida(lido_em)),              -- a primeira gravação
  atualizado_em TEXT NOT NULL CHECK (contato_hora_valida(atualizado_em)),  -- a última gravação
  PRIMARY KEY (fonte, chave_origem)
);

-- A contagem do registro de leitura pede as publicações de uma fonte e de uma etapa publicadas num dia.
CREATE INDEX idx_publicacao_fonte_dia ON publicacao (fonte, etapa, publicada_em);
-- A consulta por órgão e a consulta por cidade dos passos seguintes entram por estas duas colunas.
CREATE INDEX idx_publicacao_orgao ON publicacao (cnpj_orgao);
CREATE INDEX idx_publicacao_ibge ON publicacao (ibge);

CREATE TABLE leitura_fonte (
  fonte TEXT NOT NULL CHECK (fonte ~ '^[a-z][a-z0-9_]*$'),   -- a fonte lida, com o mesmo nome da coluna fonte de publicacao
  lista TEXT NOT NULL CHECK (lista <> ''),                    -- a lista lida dentro da fonte (no PNCP, etapa e modalidade: compra/8)
  pedaco TEXT NOT NULL CHECK (pedaco <> ''),                  -- o pedaço lido: o dia AAAA-MM-DD na fonte lida por data
  etapa TEXT NOT NULL CHECK (etapa IN ('compra', 'contrato', 'ata')),  -- a etapa das publicações que a lista traz
  modalidade INTEGER,                                         -- a modalidade da lista, nula quando a lista não separa por modalidade
  dia TEXT CHECK (dia IS NULL OR contato_data_valida(dia)),   -- o dia do pedaço, nulo na fonte lida cidade por cidade
  total_fonte INTEGER CHECK (total_fonte IS NULL OR total_fonte >= 0),  -- quantas publicações a fonte disse ter no pedaço, nulo quando ela não diz
  total_gravado INTEGER NOT NULL CHECK (total_gravado >= 0),  -- quantas o banco tinha em publicacao na hora da leitura
  primeira_leitura_em TEXT NOT NULL CHECK (contato_hora_valida(primeira_leitura_em)),  -- a primeira vez que o pedaço foi registrado
  lido_em TEXT NOT NULL CHECK (contato_hora_valida(lido_em)),  -- a leitura mais recente do pedaço
  PRIMARY KEY (fonte, lista, pedaco)
);
