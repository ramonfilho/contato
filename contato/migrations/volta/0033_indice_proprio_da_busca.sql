-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations). Para voltar atrás na nuvem,
-- o texto daqui entra como a migração seguinte, numa PR que também tira a leitura do índice em contato/compra_parecida_na_captacao.py.
-- Nenhum dado se perde: tudo o que sai daqui se monta de novo a partir da publicacao. Para só desligar o índice, sem apagar nada, basta
-- UPDATE indice_da_busca_controle SET base = NULL, novidade = NULL: a busca volta na hora ao caminho da migração 0029.

DROP TRIGGER IF EXISTS indice_da_busca_ao_inserir_ou_apagar ON publicacao;
DROP TRIGGER IF EXISTS indice_da_busca_ao_mudar ON publicacao;
DROP TRIGGER IF EXISTS indice_da_busca_ao_esvaziar ON publicacao;
DROP FUNCTION IF EXISTS anota_mudanca_no_indice_da_busca();
DROP FUNCTION IF EXISTS desliga_o_indice_da_busca();
DROP TABLE IF EXISTS indice_da_busca_palavra_1, indice_da_busca_palavra_2, indice_da_busca_palavra_3, indice_da_busca_palavra_4,
  indice_da_busca_posicao_1, indice_da_busca_posicao_2, indice_da_busca_posicao_3, indice_da_busca_posicao_4,
  indice_da_busca_bloco_1, indice_da_busca_bloco_2, indice_da_busca_bloco_3, indice_da_busca_bloco_4,
  indice_da_busca_compra_1, indice_da_busca_compra_2, indice_da_busca_compra_3, indice_da_busca_compra_4,
  indice_da_busca_raridade_1, indice_da_busca_raridade_2, indice_da_busca_raridade_3, indice_da_busca_raridade_4, indice_da_busca_trocada_3, indice_da_busca_trocada_4,
  indice_da_busca_fila, indice_da_busca_controle;
DROP SEQUENCE IF EXISTS indice_da_busca_vez;
