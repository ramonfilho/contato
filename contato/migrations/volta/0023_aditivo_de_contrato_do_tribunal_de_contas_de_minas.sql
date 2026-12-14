-- O caminho de volta da migração 0023 (14/12/2026): a tabela dos aditivos do Tribunal de Contas de Minas sai.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations, que o
-- db.listar_migracoes não lê). Para voltar atrás na nuvem, o texto daqui entra como a migração seguinte, numa PR que
-- também tira as operações aditivos_do_tribunal.gravar e aditivos_do_tribunal.contar da Lambda banco e devolve ao
-- leitor (contato/tce_mg.py) a conta dos aditivos dentro do pacote do mesmo ano.
--
-- A tabela só recebe o que o arquivo do Tribunal traz, e o arquivo continua no Mac (~/sistemas/venda/tce_mg/) e no S3.
-- Apagar a tabela não perde nada que não possa ser lido de novo. As duas colunas do contrato
-- (fim_da_vigencia_pelos_aditivos e quantidade_de_aditivos) ficam com o último valor calculado, e uma carga dos
-- contratos pelo leitor antigo devolve a elas a conta do mesmo ano.

DROP TABLE aditivo_de_contrato_do_tribunal_de_contas_de_minas;
