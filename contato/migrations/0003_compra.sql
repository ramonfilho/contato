-- 0003_compra.sql: a compra que o laço do PNCP lê fica anotada no banco (16/11/2026).
-- O laço (carga_mapa/laco.py) consulta o PNCP de 15 em 15 minutos, guarda o arquivo bruto no S3 e publica o evento
-- compra.aberta. Desde esta versão ele também grava cada compra que leu numa linha desta tabela, pela operação
-- compras.gravar da Lambda banco, a única peça da nuvem que abre o RDS. Os campos são os mesmos do evento.
-- O órgão da compra pode ser qualquer órgão do Brasil (federal, estadual ou municipal), e a tabela orgao só tem os órgãos
-- que a carga do mapa grava. Por isso cnpj_orgao e ibge guardam o que o PNCP escreveu, sem chave estrangeira, e a
-- ligação com orgao e municipio é por valor (LEFT JOIN). Vale igual para o banco venda e o banco partido.

CREATE TABLE compra (
  numero_controle TEXT PRIMARY KEY,                 -- o número de controle do PNCP, igual em toda leitura da mesma compra
  cnpj_orgao TEXT,                                  -- o CNPJ do órgão como o PNCP escreveu, sem chave estrangeira
  orgao TEXT,                                       -- a razão social do órgão no PNCP
  uf TEXT,                                          -- a UF da unidade que publicou
  ibge TEXT,                                        -- o código IBGE da cidade da unidade que publicou
  municipio TEXT,                                   -- o nome da cidade da unidade que publicou
  modalidade INTEGER,                               -- o código da modalidade no PNCP (8 é dispensa)
  modo_disputa TEXT,                                -- o modo de disputa como o PNCP escreveu
  objeto TEXT,                                      -- o objeto da compra
  valor_estimado DOUBLE PRECISION,                  -- o valor total estimado, em reais
  publicada_em TEXT CHECK (publicada_em IS NULL OR contato_hora_valida(publicada_em)),
  abre_em TEXT CHECK (abre_em IS NULL OR contato_hora_valida(abre_em)),
  encerra_em TEXT CHECK (encerra_em IS NULL OR contato_hora_valida(encerra_em)),
  link_origem TEXT,                                 -- o endereço da compra no sistema onde o órgão publicou
  lido_em TEXT NOT NULL CHECK (contato_hora_valida(lido_em)),          -- a primeira leitura pelo laço
  atualizado_em TEXT NOT NULL CHECK (contato_hora_valida(atualizado_em))  -- a última gravação pelo laço
);
