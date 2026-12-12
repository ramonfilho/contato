-- O caminho de volta da migração 0016 (12/12/2026): a tabela cidades_que_compoem_cada_consorcio sai, com o índice
-- dela, e o banco fica como na versão 15.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations, que o
-- db.listar_migracoes não lê). Para voltar atrás na nuvem, o texto daqui entra como a migração seguinte, numa PR que
-- também tira do código as operações consorcios.* da função do banco e o módulo contato/cidades_do_consorcio.py. O
-- teste test_migracao_0016_vai_e_volta roda este arquivo depois da 0016 e confere que as tabelas e as linhas de orgao
-- e de municipio ficam como na versão 15.
--
-- A volta apaga os pares consórcio e cidade que estiverem gravados, e mais nada: nenhuma linha de orgao, de municipio
-- nem de publicacao sai. O índice e as chaves estrangeiras saem junto com a tabela.

DROP TABLE cidades_que_compoem_cada_consorcio;
