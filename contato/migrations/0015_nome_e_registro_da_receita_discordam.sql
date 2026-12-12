-- Migração 0015 (12/12/2026): a tabela orgao ganha a coluna nome_e_registro_da_receita_discordam.
--
-- A coluna guarda uma anotação do cadastro: o nome do órgão diz um tipo (serviço de água e esgoto, previdência
-- municipal ou consórcio) e o registro dele na Receita diz outro. A medição de 11/12/2026 achou 507 órgãos assim, e a
-- decisão de 12/12/2026 é que eles entram no cadastro com essa anotação, para dar para separá-los depois.
--   1    o nome e o registro da Receita discordam
--   0    o nome e o registro da Receita concordam
--   nulo ainda não foi comparado (o órgão veio de uma fonte que não traz o registro da Receita, como o contrato)
--
-- A coluna nasce vazia em todas as linhas. Quem a preenche é a carga da Receita, quando ela passar a ler o tipo
-- jurídico e a atividade de cada órgão (o passo seguinte do desenho de 11/12/2026). Nenhuma linha é copiada, apagada
-- nem regravada, e a tabela publicacao não é tocada. As permissões já concedidas em orgao valem para a coluna nova. O
-- caminho de volta está em contato/migrations/volta/0015_nome_e_registro_da_receita_discordam.sql.

ALTER TABLE orgao ADD COLUMN nome_e_registro_da_receita_discordam INTEGER
  CHECK (nome_e_registro_da_receita_discordam IS NULL OR nome_e_registro_da_receita_discordam IN (0, 1));
