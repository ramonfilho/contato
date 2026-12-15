-- O caminho de volta da migração 0024 (15/12/2026): a coluna rescindido_em sai da publicacao e a tabela dos termos sai.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations, que o
-- db.listar_migracoes não lê). Para voltar atrás na nuvem, o texto daqui entra como a migração seguinte, numa PR que
-- também tira do leitor do tribunal (contato/tce_mg.py) a gravação dos termos e a chamada da ligação.
--
-- Apagar a tabela perde os termos gravados, que o leitor de cada fonte grava de novo relendo os arquivos dele. As
-- colunas fim_da_vigencia_nos_aditivos, aditivos e rescindido da publicacao ficam com o último valor que a ligação
-- escreveu: este arquivo não troca nem apaga linha da publicacao.

ALTER TABLE publicacao DROP CONSTRAINT publicacao_rescindido_em_check;
ALTER TABLE publicacao DROP COLUMN rescindido_em;
DROP TABLE termo_do_contrato;
