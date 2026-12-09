-- 0009_situacao_do_orgao.sql: o que a consulta da situação de cada órgão com cada produto pede ao banco (09/12/2026).
-- A consulta (contato/situacao.py) junta a marca de produto, a publicação e o mapa de órgãos e responde uma de seis
-- situações por órgão e por produto: tem, vence em até 120 dias, comprando agora, contrato vencido, sem evidência ou não
-- lido ainda. Ela é calculada a cada leitura, e nada dela fica guardado. Esta migração traz só o que faltava ao banco:
-- 1- o índice no fim da vigência, para achar o contrato que está perto do fim ou já venceu.
-- 2- o índice na etapa e no tipo do documento, para a contagem das publicações por tipo não ler a tabela inteira.
-- 3- a tabela conferencia_de_prorrogacao, que guarda o que a releitura de um contrato no Portal achou.
-- A conferência existe porque a prorrogação não devolve o contrato à lista por data de publicação: o contrato marcado
-- com produto e com a vigência perto do fim ou vencida é relido no Portal, junto com os aditivos dele, e o fim de
-- vigência achado fica aqui (carga_mapa/prorrogacao.py lê o Portal e contato/prorrogacao.py grava). A linha da
-- publicacao não é alterada, porque o leitor da lista regrava a linha inteira a cada leitura e apagaria a data nova.
-- A consulta usa a data mais distante entre a da publicação e as duas desta tabela.
-- A chave estrangeira aponta para a publicacao, e a conferência sai junto quando a publicação é apagada. A migração só
-- acrescenta. Vale igual para o banco venda e o banco partido, e no partido a tabela fica vazia.

CREATE INDEX idx_publicacao_fim_da_vigencia ON publicacao (vigencia_fim);
CREATE INDEX idx_publicacao_etapa_tipo ON publicacao (etapa, tipo);

CREATE TABLE conferencia_de_prorrogacao (
  fonte TEXT NOT NULL,                                -- com chave_origem, o contrato conferido (a chave de publicacao)
  chave_origem TEXT NOT NULL,                         -- a chave do contrato dentro da fonte
  conferida_em TEXT NOT NULL CHECK (contato_hora_valida(conferida_em)),  -- quando o contrato foi relido na fonte pela última vez
  fim_da_vigencia_no_contrato TEXT CHECK (fim_da_vigencia_no_contrato IS NULL OR contato_data_valida(fim_da_vigencia_no_contrato)),    -- o fim da vigência que a página do contrato mostrava na releitura
  fim_da_vigencia_nos_aditivos TEXT CHECK (fim_da_vigencia_nos_aditivos IS NULL OR contato_data_valida(fim_da_vigencia_nos_aditivos)),  -- o fim de vigência mais distante entre os aditivos, nulo quando nenhum traz data
  aditivos INTEGER NOT NULL DEFAULT 0 CHECK (aditivos >= 0),            -- quantos termos a fonte listou para o contrato (aditivo, apostilamento e rescisão)
  rescindido INTEGER NOT NULL DEFAULT 0 CHECK (rescindido IN (0, 1)),   -- 1 quando a fonte lista um termo de rescisão do contrato
  PRIMARY KEY (fonte, chave_origem),
  FOREIGN KEY (fonte, chave_origem) REFERENCES publicacao (fonte, chave_origem) ON DELETE CASCADE
);
