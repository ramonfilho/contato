-- sem_transacao
-- Migração 0038 (31/12/2026): dois índices pequenos para as duas consultas da rotina das 08:45 que ainda passavam perto dos 15 segundos.
--
-- As duas perguntam alguma coisa sobre as marcas de produto, que são perto de 30 mil, e abriam a publicação de cada marca, uma a uma, numa
-- tabela de 3,6 GB para 1 GB de memória. Em 31/12/2026 a lista das marcas de quem assina (contato/situacao.py) levou de 7 a 8 segundos em cada
-- uma das 16 páginas da aba dos órgãos com potencial, e com a contagem das tabelas rodando ao mesmo tempo passou dos 15 segundos da função
-- do banco. A fila das compras abertas (contato/compra_aberta.py) levou de 11 a 12 segundos.
--
-- idx_publicacao_orgao_fora_da_chave: a chave do Portal começa com o CNPJ do órgão, e a marca já traz a chave. Só a publicação em que o CNPJ
-- não está no começo da chave (as do Tribunal de Contas, e qualquer outra que apareça) precisa ser procurada, e só ela entra aqui.
-- idx_publicacao_compra_em_aberto: as compras não canceladas, pela chave e pelo fim do prazo. O contrato não entra, e a compra com o prazo
-- encerrado sai sem o banco abrir a linha dela.
--
-- Sem travar a escrita: CREATE INDEX CONCURRENTLY deixa as coletas gravarem enquanto o índice se monta, com um processo só, como na 0037.
-- Nenhuma linha muda. Rodar de novo não muda nada: o índice que ficou pela metade (inválido, de uma rodada que caiu) sai e é refeito.

SET max_parallel_maintenance_workers = 0;

DO $$ DECLARE nome TEXT; BEGIN
  FOR nome IN SELECT c.relname FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid
              WHERE c.relname IN ('idx_publicacao_orgao_fora_da_chave', 'idx_publicacao_compra_em_aberto')
                AND c.relnamespace = current_schema()::regnamespace AND NOT i.indisvalid LOOP
    EXECUTE format('DROP INDEX %I', nome);
  END LOOP;
END $$;

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_publicacao_orgao_fora_da_chave
  ON publicacao (fonte, chave_origem)
  INCLUDE (cnpj_orgao)
  WHERE cnpj_orgao <> LEFT(chave_origem, 14);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_publicacao_compra_em_aberto
  ON publicacao (fonte, chave_origem, encerra_em)
  WHERE etapa = 'compra' AND cancelada = 0;

RESET max_parallel_maintenance_workers;
