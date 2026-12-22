-- O caminho de volta da migração 0031 (21/12/2026): sai a função que lê a raridade das palavras com os direitos do dono.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations). Para voltar
-- atrás na nuvem, o texto daqui entra como a migração seguinte, numa PR que também devolve _frequencias, em
-- contato/compra_parecida_na_captacao.py, à leitura direta da pg_stats. Nenhum dado se perde: a função só lê a estatística.

DROP FUNCTION IF EXISTS palavras_comuns_do_objeto();
