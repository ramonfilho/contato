-- O caminho de volta da migração 0019 (12/12/2026): a coluna orgao.tipo volta à lista fechada da versão 16, sem o
-- valor associacao_de_municipios.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations, que o
-- db.listar_migracoes não lê). Para voltar atrás na nuvem, o texto daqui entra como a migração seguinte, numa PR que
-- também tira do código o tipo associacao_de_municipios. O teste test_migracao_0017_vai_e_volta roda este arquivo
-- depois da 0017 e confere que a conferência recusa o valor de novo.
--
-- A volta regrava como outro o tipo da associação que já estiver no cadastro, porque a conferência antiga não a
-- aceita, e mais nada: nenhuma linha de orgao sai, e a tabela publicacao não é tocada.

UPDATE orgao SET tipo = 'outro' WHERE tipo = 'associacao_de_municipios';

ALTER TABLE orgao DROP CONSTRAINT orgao_tipo_check;

ALTER TABLE orgao ADD CONSTRAINT orgao_tipo_check CHECK (tipo IN ('prefeitura', 'camara', 'fundo_saude',
  'fundo_assistencia', 'saae', 'rpps', 'consorcio', 'autarquia', 'outro'));
