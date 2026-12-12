-- Migração 0014 (11/12/2026): cinco tabelas passam a ter o nome que o Ramon escolheu em 09/12 e 11/12/2026.
--
-- A regra dele, de 09/12/2026: "O nome da tabela tem que dizer, em linguagem humana e natural, do que se trata."
--   publicacao_produto (migração 0008) vira contrato_potencial: cada linha diz que uma publicação cita um produto nosso.
--   leitura_fonte (migração 0006) vira progresso_da_leitura_por_data_e_fonte: quanto de um dia de uma lista de uma
--     fonte já foi lido.
--   porta (migração 0001) vira forma_de_contato: cada jeito de chegar em alguém (e-mail, telefone, perfil, formulário).
--   runs (migração 0001) vira historico_de_execucao_dos_programas_com_custo_e_erro: uma linha por execução de programa.
--   meta (criada pelo db.py antes da 0001) vira identidade_do_banco_e_ponto_de_parada_de_cada_fonte: a instância dona
--     do banco e o ponto em que cada fonte de pessoas parou de ler.
--
-- A troca muda só o nome. Nenhuma linha é copiada, apagada nem regravada, e a tabela publicacao não é tocada. As
-- permissões já concedidas e as visões heartbeat, calendario_cidade e destino acompanham a tabela, porque o Postgres as
-- guarda pelo objeto e não pelo nome. O caminho de volta está em contato/migrations/volta/0014_nomes_das_tabelas.sql.

ALTER TABLE publicacao_produto RENAME TO contrato_potencial;
ALTER TABLE leitura_fonte RENAME TO progresso_da_leitura_por_data_e_fonte;
ALTER TABLE porta RENAME TO forma_de_contato;
ALTER TABLE runs RENAME TO historico_de_execucao_dos_programas_com_custo_e_erro;
ALTER TABLE meta RENAME TO identidade_do_banco_e_ponto_de_parada_de_cada_fonte;

-- Os índices, as restrições (chave primária, chave estrangeira, valor único e conferência de coluna) e a sequência do
-- id levavam o nome antigo da tabela. Eles ganham o nome novo no mesmo lugar, para a mensagem de erro do banco citar a
-- tabela que existe. O nome que passaria de 63 caracteres (o limite do Postgres) fica como está, em vez de ser cortado.
DO $$
DECLARE
  par RECORD;
  item RECORD;
  nome_novo TEXT;
BEGIN
  FOR par IN SELECT * FROM (VALUES
      ('publicacao_produto', 'contrato_potencial'),
      ('leitura_fonte', 'progresso_da_leitura_por_data_e_fonte'),
      ('porta', 'forma_de_contato'),
      ('runs', 'historico_de_execucao_dos_programas_com_custo_e_erro'),
      ('meta', 'identidade_do_banco_e_ponto_de_parada_de_cada_fonte')) AS v (antigo, novo) LOOP
    FOR item IN SELECT c.relname::text AS nome FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid
                WHERE i.indrelid = par.novo::regclass AND c.relname::text LIKE 'idx\_' || par.antigo || '\_%'
                  AND NOT EXISTS (SELECT 1 FROM pg_constraint k WHERE k.conindid = i.indexrelid) LOOP
      nome_novo := 'idx_' || par.novo || substr(item.nome, length('idx_' || par.antigo) + 1);
      IF length(nome_novo) <= 63 THEN
        EXECUTE format('ALTER INDEX %I RENAME TO %I', item.nome, nome_novo);
      END IF;
    END LOOP;
    FOR item IN SELECT conname::text AS nome FROM pg_constraint
                WHERE conrelid = par.novo::regclass AND left(conname::text, length(par.antigo) + 1) = par.antigo || '_' LOOP
      nome_novo := par.novo || substr(item.nome, length(par.antigo) + 1);
      IF length(nome_novo) <= 63 THEN
        EXECUTE format('ALTER TABLE %I RENAME CONSTRAINT %I TO %I', par.novo, item.nome, nome_novo);
      END IF;
    END LOOP;
    IF to_regclass(par.antigo || '_id_seq') IS NOT NULL THEN
      EXECUTE format('ALTER SEQUENCE %I RENAME TO %I', par.antigo || '_id_seq', par.novo || '_id_seq');
    END IF;
  END LOOP;
END $$;

-- O nome antigo continua respondendo, como visão de uma tabela só: o Postgres aceita SELECT, INSERT, UPDATE e DELETE
-- nela e repassa para a tabela de nome novo. Na publicação, a função do banco só recebe o código novo depois desta
-- migração, e nesse intervalo o código antigo ainda lê e grava pelo nome antigo. O programa instalado no Mac e o
-- programa de fora do repositório que usam o nome antigo também continuam funcionando até serem trocados. As cinco
-- visões saem numa migração seguinte.
CREATE VIEW publicacao_produto AS SELECT * FROM contrato_potencial;
CREATE VIEW leitura_fonte AS SELECT * FROM progresso_da_leitura_por_data_e_fonte;
CREATE VIEW porta AS SELECT * FROM forma_de_contato;
CREATE VIEW runs AS SELECT * FROM historico_de_execucao_dos_programas_com_custo_e_erro;
CREATE VIEW meta AS SELECT * FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte;

-- Cada visão recebe as mesmas permissões que a tabela dela já tinha, para o usuário restrito não ser recusado no
-- intervalo entre esta migração e a concessão de permissões que a função da migração faz logo depois.
DO $$
DECLARE
  item RECORD;
BEGIN
  FOR item IN SELECT DISTINCT g.grantee::text AS papel, g.privilege_type::text AS privilegio, v.antigo
              FROM information_schema.role_table_grants g
              JOIN (VALUES ('publicacao_produto', 'contrato_potencial'),
                           ('leitura_fonte', 'progresso_da_leitura_por_data_e_fonte'),
                           ('porta', 'forma_de_contato'),
                           ('runs', 'historico_de_execucao_dos_programas_com_custo_e_erro'),
                           ('meta', 'identidade_do_banco_e_ponto_de_parada_de_cada_fonte')) AS v (antigo, novo)
                ON v.novo = g.table_name::text
              WHERE g.table_schema::text = current_schema()
                AND g.privilege_type::text IN ('SELECT', 'INSERT', 'UPDATE', 'DELETE')
                AND g.grantee::text NOT IN ('PUBLIC', current_user::text) LOOP
    EXECUTE format('GRANT %s ON %I TO %I', item.privilegio, item.antigo, item.papel);
  END LOOP;
END $$;
