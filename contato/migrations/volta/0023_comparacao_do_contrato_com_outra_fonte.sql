-- O caminho de volta da migração 0023 (15/12/2026): a tabela que liga o mesmo contrato lido em duas fontes sai.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations, que o
-- db.listar_migracoes não lê). Para voltar atrás na nuvem, o texto daqui entra como a migração seguinte, numa PR que
-- também devolve ao leitor do tribunal (contato/tce_mg.py) a gravação só na tabela do arquivo dele.
--
-- A tabela só recebe o resultado da comparação, que continua escrito, linha por linha, na tabela do arquivo do
-- tribunal (migração 0019), e que a comparação refaz a qualquer hora. Apagar a tabela não perde nada. As linhas que o
-- leitor levou para a publicacao com a fonte dele ficam onde estão: este arquivo não apaga linha da publicacao.

DROP TABLE comparacao_do_contrato_com_outra_fonte;
