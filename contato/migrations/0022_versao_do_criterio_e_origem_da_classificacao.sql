-- Migração 0022 (13/12/2026): a versão do critério e a origem em cada linha de classificacao_do_contrato_potencial.
--
-- A tabela da migração 0021 guarda o que a leitura do objeto achou em cada contrato suspeito. Faltava dizer com qual
-- texto de critério a leitura foi feita e de onde a resposta veio. Desde as decisões 986 e 987 do registro do Escritório
-- (13/12/2026), o texto do critério mora no código publicado (contato/criterio_da_classificacao.py), com um
-- identificador de versão, e cada resposta gravada guarda essa versão. Quando o texto mudar, a versão muda junto, e a
-- tabela mostra quais contratos foram lidos pelo texto antigo.
--   versao_do_criterio   o identificador do texto do critério que valia na leitura (VERSAO, no arquivo do critério)
--   origem               de onde a resposta veio: a leitura grande dos agentes de 12/12/2026, a releitura das dúvidas
--                        ou a leitura diária da nuvem
-- As duas colunas são obrigatórias e não têm valor padrão. A tabela está vazia na nuvem (conferido em 13/12/2026, só
-- de leitura), e com linha gravada esta migração falha inteira e não muda nada, em vez de inventar a versão da linha
-- antiga. Nenhuma linha é copiada, apagada nem regravada. O caminho de volta está em
-- contato/migrations/volta/0022_versao_do_criterio_e_origem_da_classificacao.sql.

ALTER TABLE classificacao_do_contrato_potencial
  ADD COLUMN versao_do_criterio TEXT NOT NULL
    CHECK (versao_do_criterio ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}(\.[0-9]+)?$'),  -- a versão do texto do critério que valia na leitura
  ADD COLUMN origem TEXT NOT NULL CHECK (origem ~ '^[a-z][a-z0-9_]*$');  -- de onde a resposta veio (passada_grande, releitura_das_duvidas e as outras)
