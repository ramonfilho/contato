-- sem_transacao
-- Migração 0035 (23/12/2026): o índice que acha os contratos de uma empresa em qualquer órgão (item 4.3, parte 2, Decisão 205).
--
-- A aba de fornecedores da tela de compras mostra para quem mais a empresa já vendeu (contato/contratos_da_empresa.py). O índice que já
-- tem o fornecedor, o da 0026, começa pela fonte e pela cidade, e a busca passava por ele uma vez por cidade do país: em 23/12/2026
-- levou de 0,2 a 2,3 s por empresa, e 6,2 s com a memória do banco fria. O limite é de 3 segundos.
--
-- Este índice põe o fornecedor na frente e a assinatura logo depois, da mais nova para a mais velha. O banco lê as primeiras linhas da
-- empresa já na ordem da tela e para. Só os contratos entram (a condição é a mesma da consulta).
--
-- O fornecedor entra como a expressão (fornecedor_cnpj || ''), que tem o mesmo valor, para só a consulta da aba usar este índice. Com a
-- coluna direta, a busca da comparação entre fontes (contato/comparacao_entre_fontes.py, consulta_dos_candidatos_sem_cnpj) trocava o índice
-- da 0026 por este e lia todos os contratos da empresa no país: numa tabela de teste de 500 mil contratos, 69.650 blocos em vez de 428.
--
-- Sem travar a escrita: CREATE INDEX CONCURRENTLY deixa as coletas gravarem enquanto o índice se monta. Ele lê a tabela duas vezes. Um
-- processo só faz a montagem, porque o banco de 1 GB tem perto de 100 MB livres e cada processo auxiliar pediria mais memória.
-- Nenhuma linha muda. Rodar de novo não muda nada: o índice que ficou pela metade (inválido, de uma rodada que caiu) sai e é refeito.

SET max_parallel_maintenance_workers = 0;

DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid
             WHERE c.relname = 'idx_publicacao_contrato_por_fornecedor_e_assinatura' AND c.relnamespace = current_schema()::regnamespace
               AND NOT i.indisvalid) THEN
    DROP INDEX idx_publicacao_contrato_por_fornecedor_e_assinatura;
  END IF;
END $$;

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_publicacao_contrato_por_fornecedor_e_assinatura
  ON publicacao ((fornecedor_cnpj || ''), assinada_em DESC NULLS LAST)
  WHERE etapa = 'contrato';

RESET max_parallel_maintenance_workers;
