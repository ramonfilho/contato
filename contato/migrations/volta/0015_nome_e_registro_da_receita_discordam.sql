-- O caminho de volta da migração 0015 (12/12/2026): a tabela orgao perde a coluna nome_e_registro_da_receita_discordam
-- e fica como na versão 14.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations, que o
-- db.listar_migracoes não lê). Para voltar atrás na nuvem, o texto daqui entra como a migração seguinte, numa PR que
-- também tira do código a leitura e a gravação da coluna. O teste test_migracao_0015_vai_e_volta roda este arquivo
-- depois da 0015 e confere que as colunas e as linhas de orgao ficam como na versão 14.
--
-- A volta apaga a anotação que estiver gravada na coluna, e mais nada: nenhuma linha de orgao sai, e a tabela
-- publicacao não é tocada. A conferência da coluna (0, 1 ou nulo) sai junto com ela.

ALTER TABLE orgao DROP COLUMN nome_e_registro_da_receita_discordam;
