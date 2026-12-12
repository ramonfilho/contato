-- Migração 0018 (12/12/2026): a tabela dos contratos lidos do arquivo do Tribunal de Contas de Minas.
--
-- O Tribunal de Contas de Minas (TCE-MG) publica em dadosabertos.tce.mg.gov.br um pacote por ano com os contratos que
-- as 853 cidades de Minas declararam ao SICOM: um zip do estado, com um zip por cidade, e dentro dele os CSVs
-- contratos, termoContrato (os aditivos), resContrato (as rescisões) e contContrato (os contratados). O programa
-- contato/jobs/tce_download.py baixa o pacote pelo Mac, e o contato/tce_mg.py lê os arquivos e grava aqui, pela
-- operação contratos_do_tribunal.gravar da Lambda banco.
--
-- Por que uma tabela separada da publicacao: a publicacao guarda o que o Portal Nacional publicou, com a chave e as
-- colunas do Portal. O Tribunal tem outra chave (o número sequencial do contrato no SICOM), não traz o CNPJ do
-- órgão, e o Ramon escreveu em 10/12/2026 "É captar tudo e filtrar pelo que temos interesse. Vamos precisar dos
-- outros contratos mais para frente.": todo contrato do arquivo entra, e a comparação com o Portal fica escrita na
-- própria linha (as três colunas da comparação), em vez de a linha ser descartada ou copiada para a publicacao.
--
-- O nome segue a regra dele de 09/12/2026: "O nome da tabela tem que dizer, em linguagem humana e natural, do que se
-- trata." Nenhum dado de pessoa entra: o signatário e o representante do arquivo ficam de fora, e o fornecedor só
-- fica quando o documento dele é um CNPJ (14 caracteres), como na publicacao.
--
-- A chave é o número sequencial do contrato no Tribunal, que é único no estado (235.083 chaves distintas em 235.100
-- linhas de 2025 e 2026 na medição de 11/12/2026, as 17 repetidas são o mesmo contrato declarado duas vezes e vale a
-- última). Carregar o mesmo arquivo de novo atualiza a linha, sem repetir.

CREATE TABLE contrato_do_tribunal_de_contas_de_minas (
  numero_sequencial_no_tribunal TEXT PRIMARY KEY CHECK (numero_sequencial_no_tribunal ~ '^[0-9]+$'),  -- seq_contrato do SICOM
  ano_do_exercicio INTEGER NOT NULL CHECK (ano_do_exercicio BETWEEN 2000 AND 2100),  -- o ano do arquivo (num_anoexercicio)
  codigo_ibge_da_cidade TEXT NOT NULL CHECK (codigo_ibge_da_cidade ~ '^[0-9]{7}$'),  -- cod_municipio, o IBGE de 7 dígitos
  numero_sequencial_do_orgao TEXT NOT NULL CHECK (numero_sequencial_do_orgao <> ''),  -- seq_orgao, a chave do órgão no SICOM
  codigo_do_orgao_na_cidade TEXT,                   -- cod_orgao, o número do órgão dentro da cidade (01 é a prefeitura na maioria)
  nome_do_orgao TEXT,                               -- nom_orgao do arquivo de órgãos do mesmo ano
  tipo_do_orgao_no_tribunal TEXT,                   -- tipo_orgao como o Tribunal escreve (02 - PREFEITURA MUNICIPAL)
  tipo_do_orgao TEXT NOT NULL CHECK (tipo_do_orgao IN ('prefeitura', 'camara', 'outro')),  -- o tipo no vocabulário da tabela orgao
  cnpj_do_orgao TEXT CHECK (cnpj_do_orgao IS NULL OR cnpj_do_orgao ~ '^[0-9A-Z]{12}[0-9]{2}$'),  -- da tabela orgao, pela cidade e pelo tipo
  numero_do_contrato TEXT,                          -- num_contrato, o número que o órgão deu
  ano_do_contrato INTEGER,                          -- num_ano_contrato
  origem_do_contrato TEXT,                          -- dsc_decorrentelicitacao (2 - LICITAÇÃO, 3 - DISPENSA OU INEXIGIBILIDADE)
  tipo_do_processo TEXT,                            -- dsc_tipo_processo
  natureza_do_objeto TEXT,                          -- dsc_naturezaobjeto (1 - OBRAS, 2 - COMPRAS E SERVIÇOS)
  objeto TEXT NOT NULL,                             -- dsc_objetocontrato
  tipo_do_instrumento TEXT,                         -- tipo_instrumento, vazio na maioria das linhas
  assinado_em TEXT CHECK (assinado_em IS NULL OR contato_data_valida(assinado_em)),  -- dat_assinatura
  vigencia_inicio TEXT CHECK (vigencia_inicio IS NULL OR contato_data_valida(vigencia_inicio)),  -- dat_iniciovigencia
  vigencia_fim TEXT CHECK (vigencia_fim IS NULL OR contato_data_valida(vigencia_fim)),  -- dat_fimvigencia
  fim_da_vigencia_pelos_aditivos TEXT CHECK (fim_da_vigencia_pelos_aditivos IS NULL OR contato_data_valida(fim_da_vigencia_pelos_aditivos)),  -- o maior dat_novo_termino dos aditivos
  quantidade_de_aditivos INTEGER NOT NULL DEFAULT 0 CHECK (quantidade_de_aditivos >= 0),  -- linhas do termoContrato do contrato
  rescindido_em TEXT CHECK (rescindido_em IS NULL OR contato_data_valida(rescindido_em)),  -- dat_rescicao do resContrato
  publicado_em TEXT CHECK (publicado_em IS NULL OR contato_data_valida(publicado_em)),  -- dat_publicacao
  veiculo_de_publicacao TEXT,                       -- dsc_veiculopublicacao
  valor_do_contrato DOUBLE PRECISION CHECK (valor_do_contrato IS NULL OR valor_do_contrato >= 0),  -- vlr_contrato
  valor_empenhado DOUBLE PRECISION CHECK (valor_empenhado IS NULL OR valor_empenhado >= 0),  -- vlr_empenhado
  valor_pago DOUBLE PRECISION CHECK (valor_pago IS NULL OR valor_pago >= 0),  -- vlr_pago
  cnpj_do_fornecedor TEXT CHECK (cnpj_do_fornecedor IS NULL OR cnpj_do_fornecedor ~ '^[0-9A-Z]{12}[0-9]{2}$'),  -- num_doc_credor, só quando é CNPJ
  nome_do_fornecedor TEXT,                          -- dsc_nome_credor, só quando o documento é CNPJ
  data_do_arquivo TEXT NOT NULL CHECK (contato_data_valida(data_do_arquivo)),  -- o dia do download (a pasta dt=AAAA-MM-DD)
  publicacao_do_portal_que_corresponde TEXT,        -- a chave_origem da publicacao (fonte pncp) que a comparação casou
  resultado_da_comparacao_com_o_portal TEXT CHECK (resultado_da_comparacao_com_o_portal IS NULL
    OR resultado_da_comparacao_com_o_portal IN ('portal_tem', 'portal_nao_tem', 'orgao_sem_cnpj')),  -- vazio é o contrato ainda não comparado
  regra_que_casou TEXT CHECK (regra_que_casou IS NULL OR regra_que_casou IN ('mesmo_valor', 'mesmo_objeto')),  -- a régua A ou a régua B
  comparado_em TEXT CHECK (comparado_em IS NULL OR contato_hora_valida(comparado_em)),  -- quando a comparação rodou
  lido_em TEXT NOT NULL CHECK (contato_hora_valida(lido_em)),  -- a primeira gravação
  atualizado_em TEXT NOT NULL CHECK (contato_hora_valida(atualizado_em))  -- a última gravação
);

-- O registro de progresso e a conferência por cidade e ano.
CREATE INDEX idx_contrato_do_tribunal_cidade_ano ON contrato_do_tribunal_de_contas_de_minas (codigo_ibge_da_cidade, ano_do_exercicio);
-- A comparação com o Portal procura pelo CNPJ do órgão e pela data de assinatura.
CREATE INDEX idx_contrato_do_tribunal_orgao_assinatura ON contrato_do_tribunal_de_contas_de_minas (cnpj_do_orgao, assinado_em);
-- A fila da comparação: o contrato ainda não comparado.
CREATE INDEX idx_contrato_do_tribunal_comparacao ON contrato_do_tribunal_de_contas_de_minas (resultado_da_comparacao_com_o_portal);
