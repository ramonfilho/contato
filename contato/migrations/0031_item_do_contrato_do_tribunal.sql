-- Migração 0031 (20/12/2026, número provisório: a fila renumera na publicação): o item de cada contrato do Tribunal de Contas de
-- Minas, com a quantidade, a unidade e o preço unitário.
--
-- Para que serve: nenhuma tabela do sistema guardava preço por item. O arquivo itemContrato do pacote do Tribunal, que a carga
-- pulava (CSVS_DA_CARGA, contato/tce_mg.py), traz uma linha por item de cada contrato, e o vlr_item é o preço unitário: a soma de
-- quantidade vezes preço fecha com o valor do contrato (em 1%) em 254 dos 270 contratos de Contagem de 2025. Quem lê esta tabela é
-- a busca de preços do item 4.1.2 (pesquisa de preços) e o "quem já vendeu" da cotação (4.4).
-- Palavras do Ramon, 18/12/2026: "a solução da ligação é a que já foi feita a carga completa por aqui, e tá subindo só a
-- funcionalidade daqui para frente? É isso que precisa ser feito." (a carga completa roda no Mac, a nuvem recebe só o que é novo).
--
-- O que muda: uma tabela nova e vazia, com o índice de palavras da descrição criado junto dela (com a tabela vazia ele nasce em
-- milissegundos, e carregar depois só acrescenta). Nenhuma tabela existente é tocada.
-- O que não muda: nenhuma outra tabela, nenhum contrato, nenhuma linha da publicacao. Nenhum dado de pessoa entra: o arquivo do
-- item traz só a descrição, a unidade, a quantidade e o preço.
-- Quem escreve: contato/item_do_contrato_do_tribunal.py, pela operação itens_do_contrato_do_tribunal.gravar da função do banco,
-- chamada por contato/tce_mg.py (carregar), uma cidade e um ano por vez.
--
-- O nome segue a regra do Ramon de 09/12/2026: "O nome da tabela tem que dizer, em linguagem humana e natural, do que se trata."
-- A chave é o número sequencial do item no Tribunal (seq_item_contrato), único no estado como o do contrato. A coluna que liga ao
-- contrato (numero_sequencial_no_tribunal) não tem chave estrangeira: o item de um contrato que o arquivo não traz fica guardado
-- (como o termo da 0024) e carregar o mesmo arquivo de novo atualiza a linha em vez de repetir.
--
-- O índice de palavras: GIN sobre to_tsvector('portuguese', ...) da descrição sem acento e sem maiúscula. A expressão usa só funções
-- do próprio Postgres (translate), de propósito, para esta migração não depender de função criada por outra. Quem busca por
-- palavra tem de escrever a MESMA expressão, senão o índice não é usado:
--   to_tsvector('portuguese', translate(descricao, 'ÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇáàâãäéèêëíìîïóòôõöúùûüçABCDEFGHIJKLMNOPQRSTUVWXYZ',
--                                                   'aaaaaeeeeiiiiooooouuuucaaaaaeeeeiiiiooooouuuucabcdefghijklmnopqrstuvwxyz'))

CREATE TABLE item_do_contrato_do_tribunal (
  numero_sequencial_do_item_no_tribunal TEXT PRIMARY KEY CHECK (numero_sequencial_do_item_no_tribunal ~ '^[0-9]+$'),  -- seq_item_contrato do SICOM
  numero_sequencial_no_tribunal TEXT NOT NULL CHECK (numero_sequencial_no_tribunal ~ '^[0-9]+$'),  -- seq_contrato: o contrato dono do item
  ano_do_exercicio INTEGER NOT NULL CHECK (ano_do_exercicio BETWEEN 2000 AND 2100),  -- o ano do arquivo em que o item veio
  codigo_ibge_da_cidade TEXT NOT NULL CHECK (codigo_ibge_da_cidade ~ '^[0-9]{7}$'),  -- o IBGE de 7 dígitos da cidade do arquivo
  numero_sequencial_do_orgao TEXT,                  -- seq_orgao, a chave do órgão no SICOM
  codigo_do_item TEXT,                              -- cod_item, o código que o órgão deu ao item (não é o do catálogo federal)
  descricao TEXT NOT NULL,                          -- dsc_item
  unidade_de_medida TEXT,                           -- dsc_unid_medida (UNIDADE, SERVIÇO, QUILOGRAMA...), vazio em parte das linhas
  quantidade NUMERIC CHECK (quantidade IS NULL OR quantidade >= 0),  -- num_quant_item, vazio quando o arquivo não traz número
  preco_unitario NUMERIC CHECK (preco_unitario IS NULL OR preco_unitario >= 0),  -- vlr_item, o preço de uma unidade, em reais
  origem_do_codigo TEXT,                            -- dsc_tipo_material_serv (1 - SINAPI, 3 - OUTRAS TABELAS OFICIAIS, 4 - PRÓPRIO)
  codigo_sinapi TEXT,                               -- cod_item_sinapi, só nas obras que usam a tabela SINAPI
  codigo_sicro TEXT,                                -- cod_item_sicro, só nas obras que usam a tabela SICRO
  data_do_arquivo TEXT NOT NULL CHECK (contato_data_valida(data_do_arquivo)),  -- o dia do download (a pasta dt=AAAA-MM-DD)
  lido_em TEXT NOT NULL CHECK (contato_hora_valida(lido_em)),  -- a primeira gravação
  atualizado_em TEXT NOT NULL CHECK (contato_hora_valida(atualizado_em))  -- a última gravação
);

-- Os itens de um contrato (a soma de quantidade vezes preço, a lista da cotação).
CREATE INDEX idx_item_do_contrato_do_tribunal_pelo_contrato ON item_do_contrato_do_tribunal (numero_sequencial_no_tribunal);
-- A conferência por cidade e ano: as linhas gravadas contra as do arquivo.
CREATE INDEX idx_item_do_contrato_do_tribunal_cidade_ano ON item_do_contrato_do_tribunal (codigo_ibge_da_cidade, ano_do_exercicio);
-- A busca por palavras da descrição, criada junto da tabela vazia.
CREATE INDEX idx_item_do_contrato_do_tribunal_palavras_da_descricao ON item_do_contrato_do_tribunal USING gin (
  to_tsvector('portuguese', translate(descricao,
    'ÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇáàâãäéèêëíìîïóòôõöúùûüçABCDEFGHIJKLMNOPQRSTUVWXYZ',
    'aaaaaeeeeiiiiooooouuuucaaaaaeeeeiiiiooooouuuucabcdefghijklmnopqrstuvwxyz')));
