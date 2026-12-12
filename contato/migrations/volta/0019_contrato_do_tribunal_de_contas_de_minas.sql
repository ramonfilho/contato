-- O caminho de volta da migração 0019 (12/12/2026): a tabela dos contratos do Tribunal de Contas de Minas sai.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations, que o
-- db.listar_migracoes não lê). Para voltar atrás na nuvem, o texto daqui entra como a migração seguinte, numa PR que
-- também tira a operação contratos_do_tribunal.gravar da Lambda banco e o módulo contato/tce_mg.py.
--
-- A tabela só recebe o que o arquivo do Tribunal traz, e o arquivo continua no Mac (~/sistemas/venda/tce_mg/) e no S3.
-- Apagar a tabela não perde nada que não possa ser lido de novo pelo mesmo programa.

DROP TABLE contrato_do_tribunal_de_contas_de_minas;
