-- O caminho de volta da migração 0025 (15/12/2026): as seis colunas que só uma fonte publica saem da publicacao.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations, que o
-- db.listar_migracoes não lê). Para voltar atrás na nuvem, o texto daqui entra como a migração seguinte, numa PR que
-- também tira do leitor do tribunal (contato/tce_mg.py) os seis pares novos de _PARA_A_TABELA_COMUM.
--
-- Apagar as colunas não perde informação: a tabela do arquivo do Tribunal continua com as seis, e levar os contratos
-- de novo enche as colunas outra vez. Este arquivo não troca nem apaga linha da publicacao.

ALTER TABLE publicacao DROP CONSTRAINT publicacao_valor_pago_check;
ALTER TABLE publicacao DROP CONSTRAINT publicacao_valor_empenhado_check;
ALTER TABLE publicacao DROP CONSTRAINT publicacao_chave_do_orgao_na_fonte_check;
ALTER TABLE publicacao DROP CONSTRAINT publicacao_ano_do_exercicio_check;
ALTER TABLE publicacao
  DROP COLUMN valor_pago,
  DROP COLUMN valor_empenhado,
  DROP COLUMN veiculo_de_publicacao,
  DROP COLUMN natureza_do_objeto,
  DROP COLUMN chave_do_orgao_na_fonte,
  DROP COLUMN ano_do_exercicio;
