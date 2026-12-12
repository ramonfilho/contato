-- O caminho de volta da migração 0014 (11/12/2026): as cinco tabelas voltam ao nome que tinham na versão 13.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations, que o
-- db.listar_migracoes não lê). Para voltar atrás na nuvem, o texto daqui entra como a migração seguinte, numa PR que
-- também devolve o código aos nomes antigos. O teste test_migracao_0014_vai_e_volta roda este arquivo depois da 0014 e
-- confere que as tabelas, as linhas, os índices, as restrições, as sequências e as permissões ficam como na versão 13.
--
-- Nenhuma linha é copiada, apagada nem regravada. As cinco visões de nome antigo saem antes, porque o nome delas é o
-- nome que a tabela volta a ter.

DROP VIEW publicacao_produto;
DROP VIEW leitura_fonte;
DROP VIEW porta;
DROP VIEW runs;
DROP VIEW meta;

ALTER TABLE contrato_potencial RENAME TO publicacao_produto;
ALTER TABLE progresso_da_leitura_por_data_e_fonte RENAME TO leitura_fonte;
ALTER TABLE forma_de_contato RENAME TO porta;
ALTER TABLE historico_de_execucao_dos_programas_com_custo_e_erro RENAME TO runs;
ALTER TABLE identidade_do_banco_e_ponto_de_parada_de_cada_fonte RENAME TO meta;

DO $$
DECLARE
  par RECORD;
  item RECORD;
BEGIN
  FOR par IN SELECT * FROM (VALUES
      ('publicacao_produto', 'contrato_potencial'),
      ('leitura_fonte', 'progresso_da_leitura_por_data_e_fonte'),
      ('porta', 'forma_de_contato'),
      ('runs', 'historico_de_execucao_dos_programas_com_custo_e_erro'),
      ('meta', 'identidade_do_banco_e_ponto_de_parada_de_cada_fonte')) AS v (antigo, novo) LOOP
    FOR item IN SELECT c.relname::text AS nome FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid
                WHERE i.indrelid = par.antigo::regclass AND c.relname::text LIKE 'idx\_' || par.novo || '\_%'
                  AND NOT EXISTS (SELECT 1 FROM pg_constraint k WHERE k.conindid = i.indexrelid) LOOP
      EXECUTE format('ALTER INDEX %I RENAME TO %I', item.nome,
                     'idx_' || par.antigo || substr(item.nome, length('idx_' || par.novo) + 1));
    END LOOP;
    FOR item IN SELECT conname::text AS nome FROM pg_constraint
                WHERE conrelid = par.antigo::regclass AND left(conname::text, length(par.novo) + 1) = par.novo || '_' LOOP
      EXECUTE format('ALTER TABLE %I RENAME CONSTRAINT %I TO %I', par.antigo, item.nome,
                     par.antigo || substr(item.nome, length(par.novo) + 1));
    END LOOP;
    IF to_regclass(par.novo || '_id_seq') IS NOT NULL THEN
      EXECUTE format('ALTER SEQUENCE %I RENAME TO %I', par.novo || '_id_seq', par.antigo || '_id_seq');
    END IF;
  END LOOP;
END $$;
