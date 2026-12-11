-- Migração 0013 (11/12/2026): a conferência de prorrogação passa a morar em 5 colunas da publicacao.
--
-- A tabela conferencia_de_prorrogacao (migração 0009) tinha a mesma chave da publicacao (fonte e chave_origem), uma
-- linha por contrato relido, e 228 linhas em 11/12/2026. As 5 colunas dela cabem na linha do contrato: quando ele foi
-- relido, o fim da vigência na página do contrato, o fim mais distante entre os aditivos, quantos termos a fonte
-- listou e se há rescisão. No contrato nunca relido as 5 ficam vazias.
--
-- A gravação do leitor (publicacoes.gravar) atualiza só as colunas que ela lista, então a releitura da lista não
-- apaga o que a conferência gravou. O motivo da tabela separada, escrito na 0009, não vale mais.
--
-- A trava na publicacao (2,2 milhões de linhas em 11/12/2026): coluna sem valor padrão só muda o cadastro da tabela e
-- não regrava nenhuma linha. A regra de formato de cada coluna entra como NOT VALID: ela vale para toda gravação nova
-- e não varre as linhas antigas, que nascem vazias. A cópia acha cada contrato pela chave primária. Se alguma linha da
-- tabela antiga não chegar à publicacao, o bloco levanta erro, a transação volta atrás e a tabela antiga fica.
-- Nenhuma linha da publicacao é apagada.

ALTER TABLE publicacao
  ADD COLUMN conferida_em TEXT,                  -- quando o contrato foi relido na fonte pela última vez, vazio no nunca relido
  ADD COLUMN fim_da_vigencia_no_contrato TEXT,   -- o fim da vigência que a página do contrato mostrava na releitura
  ADD COLUMN fim_da_vigencia_nos_aditivos TEXT,  -- o fim de vigência mais distante entre os aditivos, vazio quando nenhum traz data
  ADD COLUMN aditivos INTEGER,                   -- quantos termos a fonte listou (aditivo, apostilamento e rescisão)
  ADD COLUMN rescindido INTEGER;                 -- 1 quando a fonte lista um termo de rescisão do contrato

ALTER TABLE publicacao
  ADD CONSTRAINT publicacao_conferida_em_check
    CHECK (conferida_em IS NULL OR contato_hora_valida(conferida_em)) NOT VALID,
  ADD CONSTRAINT publicacao_fim_da_vigencia_no_contrato_check
    CHECK (fim_da_vigencia_no_contrato IS NULL OR contato_data_valida(fim_da_vigencia_no_contrato)) NOT VALID,
  ADD CONSTRAINT publicacao_fim_da_vigencia_nos_aditivos_check
    CHECK (fim_da_vigencia_nos_aditivos IS NULL OR contato_data_valida(fim_da_vigencia_nos_aditivos)) NOT VALID,
  ADD CONSTRAINT publicacao_aditivos_check CHECK (aditivos IS NULL OR aditivos >= 0) NOT VALID,
  ADD CONSTRAINT publicacao_rescindido_check CHECK (rescindido IS NULL OR rescindido IN (0, 1)) NOT VALID;

UPDATE publicacao p
SET conferida_em = c.conferida_em,
    fim_da_vigencia_no_contrato = c.fim_da_vigencia_no_contrato,
    fim_da_vigencia_nos_aditivos = c.fim_da_vigencia_nos_aditivos,
    aditivos = c.aditivos,
    rescindido = c.rescindido
FROM conferencia_de_prorrogacao c
WHERE p.fonte = c.fonte AND p.chave_origem = c.chave_origem;

DO $$
DECLARE
  na_antiga BIGINT;
  copiadas BIGINT;
BEGIN
  SELECT COUNT(*) INTO na_antiga FROM conferencia_de_prorrogacao;
  SELECT COUNT(*) INTO copiadas
  FROM conferencia_de_prorrogacao c
  JOIN publicacao p ON p.fonte = c.fonte AND p.chave_origem = c.chave_origem
  WHERE p.conferida_em = c.conferida_em;
  IF copiadas <> na_antiga THEN
    RAISE EXCEPTION 'a migracao 0013 nao apaga a conferencia_de_prorrogacao: % de % linhas chegaram a publicacao',
      copiadas, na_antiga;
  END IF;
  RAISE NOTICE 'migracao 0013: % conferencias copiadas para a publicacao', copiadas;
END $$;

DROP TABLE conferencia_de_prorrogacao;
