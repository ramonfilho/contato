-- Migração 0012 (11/12/2026): duas tabelas passam a ter o nome que o Ramon escolheu em 09/12/2026.
--
-- A regra dele, de 09/12/2026: "O nome da tabela tem que dizer, em linguagem humana e natural, do que se trata."
-- publicacao_produto (migração 0008) vira contrato_potencial: cada linha diz que uma publicação cita um produto nosso.
-- leitura_fonte (migração 0006) vira progresso_da_leitura_por_data_e_fonte: cada linha diz quanto de um dia de uma
-- lista de uma fonte já foi lido.
--
-- A troca muda só o nome. Nenhuma linha é copiada, apagada nem regravada, e a tabela publicacao não é tocada. As
-- permissões já concedidas acompanham a tabela, porque o Postgres as guarda pelo objeto e não pelo nome.

ALTER TABLE publicacao_produto RENAME TO contrato_potencial;
ALTER TABLE leitura_fonte RENAME TO progresso_da_leitura_por_data_e_fonte;

-- Os índices e as restrições (chave primária, chave estrangeira e conferência de coluna) levavam o nome antigo da
-- tabela. Eles ganham o nome novo no mesmo lugar, para a mensagem de erro do banco citar a tabela que existe.
DO $$
DECLARE
  par RECORD;
  item RECORD;
BEGIN
  FOR par IN SELECT * FROM (VALUES ('publicacao_produto', 'contrato_potencial'),
                                   ('leitura_fonte', 'progresso_da_leitura_por_data_e_fonte')) AS v (antigo, novo) LOOP
    FOR item IN SELECT c.relname FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid
                WHERE i.indrelid = par.novo::regclass AND position(par.antigo IN c.relname) > 0
                  AND NOT EXISTS (SELECT 1 FROM pg_constraint k WHERE k.conindid = i.indexrelid) LOOP
      EXECUTE format('ALTER INDEX %I RENAME TO %I', item.relname, replace(item.relname, par.antigo, par.novo));
    END LOOP;
    FOR item IN SELECT conname FROM pg_constraint
                WHERE conrelid = par.novo::regclass AND left(conname, length(par.antigo) + 1) = par.antigo || '_' LOOP
      EXECUTE format('ALTER TABLE %I RENAME CONSTRAINT %I TO %I', par.novo, item.conname,
                     par.novo || substr(item.conname, length(par.antigo) + 1));
    END LOOP;
  END LOOP;
END $$;

-- O nome antigo continua respondendo, como visão de uma tabela só: o Postgres aceita SELECT, INSERT, UPDATE e DELETE
-- nela e repassa para a tabela de nome novo. Na publicação, a função do banco só recebe o código novo depois desta
-- migração, e nesse intervalo o código antigo ainda grava pelo nome antigo. O programa de fora do repositório que lê
-- pelo nome antigo também continua funcionando até ser trocado. As duas visões saem numa migração seguinte.
CREATE VIEW publicacao_produto AS SELECT * FROM contrato_potencial;
CREATE VIEW leitura_fonte AS SELECT * FROM progresso_da_leitura_por_data_e_fonte;

-- Cada visão recebe as mesmas permissões que a tabela dela já tinha, para o usuário restrito não ser recusado no
-- intervalo entre esta migração e a concessão de permissões que a função da migração faz logo depois.
DO $$
DECLARE
  item RECORD;
BEGIN
  FOR item IN SELECT DISTINCT g.grantee::text AS papel, g.privilege_type::text AS privilegio, v.antigo
              FROM information_schema.role_table_grants g
              JOIN (VALUES ('publicacao_produto', 'contrato_potencial'),
                           ('leitura_fonte', 'progresso_da_leitura_por_data_e_fonte')) AS v (antigo, novo)
                ON v.novo = g.table_name::text
              WHERE g.table_schema::text = current_schema()
                AND g.privilege_type::text IN ('SELECT', 'INSERT', 'UPDATE', 'DELETE')
                AND g.grantee::text NOT IN ('PUBLIC', current_user::text) LOOP
    EXECUTE format('GRANT %s ON %I TO %I', item.privilegio, item.antigo, item.papel);
  END LOOP;
END $$;
