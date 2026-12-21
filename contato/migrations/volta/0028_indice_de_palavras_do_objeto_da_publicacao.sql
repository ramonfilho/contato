-- O caminho de volta da migração 0028 (20/12/2026): sai o índice de palavras do objeto da publicacao e saem as duas funções que ele usa.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations). Para voltar
-- atrás na nuvem, o texto daqui entra como a migração seguinte, numa PR que também tira a busca de compra parecida na captação
-- (contato/compra_parecida_na_captacao.py e a operação compras_parecidas.buscar da Lambda do banco), que lê o índice e chama as
-- funções. A volta da 0029 vem antes desta, porque os gatilhos da 0029 chamam normaliza_busca. Nenhum dado se perde: o índice e as
-- funções saem do objeto que continua na publicacao.

DROP INDEX IF EXISTS idx_publicacao_palavras_do_objeto;
DROP FUNCTION IF EXISTS normaliza_busca(TEXT);
DROP FUNCTION IF EXISTS dobra_texto(TEXT);
