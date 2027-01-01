-- sem_transacao
-- Migração 0037 (31/12/2026): o índice da fila de contratos que a conferência de prorrogação relê no Portal.
--
-- A operação prorrogacoes.a_conferir (contato/prorrogacao.py) procura um a um os contratos com produto e os dos órgãos do cliente, perto de
-- 22 mil. Para ver a data de fim de cada um, o banco abria a linha inteira na tabela, que tem 3,6 GB para 1 GB de memória. De 27/12 a
-- 31/12/2026 a consulta levou de 13 a 17 segundos, e a função do banco cai em 15. Trocar só o texto da consulta não basta: numa cópia com
-- 4,5 milhões de contratos ela lia 30 mil páginas do disco, com o texto novo 29 mil, e com este índice 10 mil.
--
-- A chave é a do contrato, e as outras colunas são as que a consulta lê. Com todas no índice, o banco só abre a linha na tabela quando a
-- página dela mudou há pouco. A condição é a mesma da consulta: contrato não cancelado, com fim de 01/12/2025 em diante ou com data de fim
-- achada na releitura ou num aditivo. A fila aceita o fim de até 12 meses atrás, e por isso o contrato mais antigo que isso não faz falta. A
-- condição deixou o índice da cópia com 233 MB, em vez de 400 MB. A data é fixa porque o banco não aceita a data de hoje nesse lugar. Ela
-- não vence: com o tempo o índice só guarda contrato antigo a mais.
-- A anotação da recusa (recusa_do_portal) tem no máximo uns 280 caracteres (carga_mapa/recusa_do_portal.py), longe do limite de 2.700 bytes
-- por linha do índice.
--
-- Sem travar a escrita: CREATE INDEX CONCURRENTLY deixa as coletas gravarem enquanto o índice se monta, com um processo só, como na 0035.
-- Nenhuma linha muda. Rodar de novo não muda nada: o índice que ficou pela metade (inválido, de uma rodada que caiu) sai e é refeito.

SET max_parallel_maintenance_workers = 0;

DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid
             WHERE c.relname = 'idx_publicacao_fila_da_prorrogacao' AND c.relnamespace = current_schema()::regnamespace
               AND NOT i.indisvalid) THEN
    DROP INDEX idx_publicacao_fila_da_prorrogacao;
  END IF;
END $$;

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_publicacao_fila_da_prorrogacao
  ON publicacao (fonte, chave_origem, vigencia_fim)
  INCLUDE (cnpj_orgao, conferida_em, fim_da_vigencia_no_contrato, fim_da_vigencia_nos_aditivos, rescindido, recusa_do_portal)
  WHERE etapa = 'contrato' AND cancelada = 0
    AND (vigencia_fim >= '2025-12-01' OR fim_da_vigencia_no_contrato IS NOT NULL OR fim_da_vigencia_nos_aditivos IS NOT NULL);

RESET max_parallel_maintenance_workers;
