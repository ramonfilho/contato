-- O caminho de volta da migração das linhas e tentativas de cada rodada (23/12/2026). As contagens gravadas se perdem, e o resto da linha
-- (começo, fim, estado, erro e custo) fica.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations). Para voltar
-- atrás na nuvem, o texto daqui entra como a migração seguinte, depois de o código parar de gravar as três colunas.

ALTER TABLE historico_de_execucao_dos_programas_com_custo_e_erro
  DROP CONSTRAINT historico_contagens_da_rodada_check,
  DROP COLUMN lidas,
  DROP COLUMN gravadas,
  DROP COLUMN tentativas;
