-- O caminho de volta da migração 0029 (20/12/2026): saem os três gatilhos da publicacao, a função que eles chamam e a tabela das
-- palavras guardadas para a busca.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations). Para voltar
-- atrás na nuvem, o texto daqui entra como a migração seguinte, numa PR que também devolve contato/compra_parecida_na_captacao.py à
-- leitura das candidatas pelo índice da 0028 na própria publicacao. Nenhum dado se perde: a tabela só guarda o que sai do objeto da
-- publicacao. A cópia de trabalho do preenchimento só existe se a migração caiu no meio, e sai junto.

DROP TRIGGER IF EXISTS palavras_da_publicacao_ao_inserir_ou_apagar ON publicacao;
DROP TRIGGER IF EXISTS palavras_da_publicacao_ao_mudar ON publicacao;
DROP TRIGGER IF EXISTS palavras_da_publicacao_ao_esvaziar ON publicacao;
DROP FUNCTION IF EXISTS guarda_palavras_da_publicacao();
DROP TABLE IF EXISTS palavras_da_publicacao;
DROP TABLE IF EXISTS palavras_da_publicacao_ordenada;
