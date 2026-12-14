-- Migração 0023 (14/12/2026): a tabela dos aditivos dos contratos do Tribunal de Contas de Minas.
--
-- O pacote anual do Tribunal traz, no zip de cada cidade, o termoContrato.csv, com os aditivos declarados naquele ano.
-- Até aqui o leitor (contato/tce_mg.py) resumia os aditivos em duas colunas do contrato (o maior novo término e a
-- contagem) e só quando o contrato estava no pacote do mesmo ano. O aditivo de 2025 ou 2026 de um contrato de 2022 era
-- lido e jogado fora, e o contrato aparecia como vencido. Na medição de 14/12/2026 sobre os cinco pacotes de 2022 a
-- 2026, de 535.984 aditivos só 116.741 achavam o contrato no pacote do mesmo ano, 273.052 achavam só em pacote de
-- outro ano e 146.191 em nenhum (o contrato nasceu antes de 2022).
--
-- Esta tabela guarda todo aditivo, de qualquer ano, com a chave do contrato dele. A gravação
-- (aditivos_do_tribunal.gravar e contratos_do_tribunal.gravar, na Lambda banco) refaz, na mesma transação, as duas
-- colunas que já existem na linha do contrato (fim_da_vigencia_pelos_aditivos e quantidade_de_aditivos), olhando os
-- aditivos de todos os anos. Nenhuma coluna da tabela dos contratos muda de nome ou de tipo.
--
-- Não há chave estrangeira para o contrato, de propósito: o aditivo cujo contrato não está em pacote nenhum fica
-- guardado e contado, sem contrato inventado, e passa a valer no dia em que o contrato dele entrar.
--
-- A chave é o número sequencial do aditivo no Tribunal (seq_termo_aditivo), único no estado: 535.984 chaves distintas
-- em 535.984 linhas dos cinco pacotes, nenhuma repetida entre anos ou entre cidades (medição de 14/12/2026). Carregar
-- o mesmo arquivo de novo atualiza a linha, sem repetir. Nenhum dado de pessoa entra, e o texto livre do aditivo
-- (dsc_alteracao) fica de fora. O nome segue a regra de 09/12/2026 ("O nome da tabela tem que dizer, em linguagem
-- humana e natural, do que se trata."). O caminho de volta está em
-- contato/migrations/volta/0023_aditivo_de_contrato_do_tribunal_de_contas_de_minas.sql.

CREATE TABLE aditivo_de_contrato_do_tribunal_de_contas_de_minas (
  numero_sequencial_do_aditivo_no_tribunal TEXT PRIMARY KEY CHECK (numero_sequencial_do_aditivo_no_tribunal ~ '^[0-9]+$'),  -- seq_termo_aditivo do SICOM
  numero_sequencial_do_contrato_no_tribunal TEXT NOT NULL CHECK (numero_sequencial_do_contrato_no_tribunal ~ '^[0-9]+$'),  -- seq_contrato, a chave do contrato, com ou sem linha na tabela dos contratos
  ano_do_exercicio INTEGER NOT NULL CHECK (ano_do_exercicio BETWEEN 2000 AND 2100),  -- o ano do pacote em que o aditivo veio
  codigo_ibge_da_cidade TEXT NOT NULL CHECK (codigo_ibge_da_cidade ~ '^[0-9]{7}$'),  -- o IBGE de 7 dígitos do zip da cidade
  numero_sequencial_do_orgao TEXT,                  -- seq_orgao, a chave do órgão no SICOM
  numero_do_aditivo TEXT,                           -- num_termo_aditivo, o número que o órgão deu ao aditivo
  assinado_em TEXT CHECK (assinado_em IS NULL OR contato_data_valida(assinado_em)),  -- dat_ass_termo, a assinatura do aditivo
  tipo_do_aditivo TEXT,                             -- dsc_tipo_termo (7 - ALTERAÇÃO DE PRAZO DE VIGENCIA, 4 - REAJUSTE)
  alteracao_de_valor TEXT,                          -- dsc_tipo_alteracao (1 - ACRESCIMO DE VALOR, 3 - NÃO HOUVE ALTERAÇÃO DE VALOR)
  valor_do_aditivo DOUBLE PRECISION CHECK (valor_do_aditivo IS NULL OR valor_do_aditivo >= 0),  -- vlr_termo_aditivo
  novo_fim_da_vigencia TEXT CHECK (novo_fim_da_vigencia IS NULL OR contato_data_valida(novo_fim_da_vigencia)),  -- dat_novo_termino, vazio no aditivo que não muda o prazo
  data_do_arquivo TEXT NOT NULL CHECK (contato_data_valida(data_do_arquivo)),  -- o dia do download (a pasta dt=AAAA-MM-DD)
  lido_em TEXT NOT NULL CHECK (contato_hora_valida(lido_em)),  -- a primeira gravação
  atualizado_em TEXT NOT NULL CHECK (contato_hora_valida(atualizado_em))  -- a última gravação
);

-- A conta das duas colunas do contrato procura os aditivos pela chave do contrato.
CREATE INDEX idx_aditivo_do_tribunal_pelo_contrato ON aditivo_de_contrato_do_tribunal_de_contas_de_minas (numero_sequencial_do_contrato_no_tribunal);
