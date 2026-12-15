-- 0024: o aditivo e a rescisão de contrato de qualquer fonte, num lugar só, com a fonte na linha (15/12/2026).
--
-- Palavras do Ramon, 15/12/2026, "3.7.2- aprovado, pode construir.", sobre o texto: "O aditivo de qualquer fonte mora
-- num lugar só, também com a fonte na linha." No mesmo dia, sobre a rescisão: "5- Entra.", com o texto "entrar, com o
-- contrato rescindido valendo como encerrado na data da rescisão".
--
-- O que muda: nasce a tabela termo_do_contrato, vazia, com uma linha por aditivo ou rescisão que uma fonte entrega. A
-- linha traz a fonte, a chave do termo nessa fonte e a chave do contrato nessa fonte (a mesma chave_origem da
-- publicacao). O termo entra com ou sem o contrato dele na base, e nenhuma chave estrangeira o prende à publicacao. A
-- publicacao ganha a coluna rescindido_em, a data da rescisão, vazia em toda linha que já existe.
-- O que não muda: nenhuma linha da publicacao é trocada nem apagada, a tabela do arquivo do Tribunal fica inteira, e a
-- conferência de prorrogação do Portal continua escrevendo as colunas dela como antes.
-- Quem escreve: contato/termo_do_contrato.py, pela Lambda banco (operação termos_do_contrato.gravar).

CREATE TABLE termo_do_contrato (
  fonte TEXT NOT NULL CHECK (fonte <> ''),                 -- a fonte que entregou o termo, a mesma palavra da publicacao.fonte
  tipo TEXT NOT NULL CHECK (tipo IN ('aditivo', 'rescisao')),  -- o que o termo é
  chave_origem TEXT NOT NULL CHECK (chave_origem <> ''),   -- a chave do termo na fonte
  chave_origem_do_contrato TEXT NOT NULL CHECK (chave_origem_do_contrato <> ''),  -- a chave do contrato na fonte, a publicacao.chave_origem dele, com ou sem linha na publicacao
  numero TEXT,                                             -- o número que o órgão deu ao termo
  tipo_na_fonte TEXT,                                      -- o tipo do termo nas palavras da fonte
  alteracao_de_valor TEXT,                                 -- o que o termo fez com o valor, nas palavras da fonte
  valor DOUBLE PRECISION CHECK (valor IS NULL OR valor >= 0),  -- o valor do termo
  assinado_em TEXT CHECK (assinado_em IS NULL OR contato_data_valida(assinado_em)),  -- a assinatura do termo
  novo_fim_da_vigencia TEXT CHECK (novo_fim_da_vigencia IS NULL OR contato_data_valida(novo_fim_da_vigencia)),  -- a data nova de fim que o aditivo dá ao contrato, vazia no aditivo que não muda o prazo
  rescindido_em TEXT CHECK (rescindido_em IS NULL OR contato_data_valida(rescindido_em)),  -- a data da rescisão
  ano_do_arquivo INTEGER CHECK (ano_do_arquivo IS NULL OR ano_do_arquivo BETWEEN 2000 AND 2100),  -- o ano do arquivo em que a fonte entregou o termo, quando a fonte entrega por ano
  lido_em TEXT NOT NULL CHECK (contato_hora_valida(lido_em)),  -- a primeira gravação
  atualizado_em TEXT NOT NULL CHECK (contato_hora_valida(atualizado_em)),  -- a última gravação
  PRIMARY KEY (fonte, tipo, chave_origem),
  CONSTRAINT termo_do_contrato_data_nova_so_no_aditivo CHECK (tipo = 'aditivo' OR novo_fim_da_vigencia IS NULL),
  CONSTRAINT termo_do_contrato_rescisao_so_na_rescisao CHECK (tipo = 'rescisao' OR rescindido_em IS NULL)
);

CREATE INDEX idx_termo_do_contrato_pelo_contrato ON termo_do_contrato (fonte, chave_origem_do_contrato);

ALTER TABLE publicacao
  ADD COLUMN rescindido_em TEXT;                 -- a data da rescisão do contrato, quando a fonte entrega o termo de rescisão com data
ALTER TABLE publicacao
  ADD CONSTRAINT publicacao_rescindido_em_check CHECK (rescindido_em IS NULL OR contato_data_valida(rescindido_em)) NOT VALID;
