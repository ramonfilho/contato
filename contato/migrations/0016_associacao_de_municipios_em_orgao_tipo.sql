-- Migração 0016 (12/12/2026): a coluna orgao.tipo passa a aceitar o valor associacao_de_municipios.
--
-- A associação de municípios (a AMM, a AMESP, a Associação dos Municípios do Alto Rio Pardo) é alvo da Bring Data
-- (Ramon, 12/12/2026, 09:19: "Associação de municípios é justamente um alvo que já discutimos e já falamos que é alvo
-- nosso"), e entra no cadastro com tipo próprio, separado do consórcio, porque o registro dela na Receita é de
-- associação privada (natureza 3999) ou de consórcio público (1210), e o contrato dela com uma cidade não é rateio.
-- A lista fechada de orgao.tipo mora na conferência orgao_tipo_check, escrita na 0001 junto da coluna, e por isso a
-- conferência é refeita com o valor novo. Nenhuma linha é copiada, apagada nem regravada, e a tabela publicacao não é
-- tocada. As permissões já concedidas em orgao continuam valendo. O caminho de volta está em
-- contato/migrations/volta/0016_associacao_de_municipios_em_orgao_tipo.sql.

ALTER TABLE orgao DROP CONSTRAINT orgao_tipo_check;

ALTER TABLE orgao ADD CONSTRAINT orgao_tipo_check CHECK (tipo IN ('prefeitura', 'camara', 'fundo_saude',
  'fundo_assistencia', 'saae', 'rpps', 'consorcio', 'associacao_de_municipios', 'autarquia', 'outro'));
