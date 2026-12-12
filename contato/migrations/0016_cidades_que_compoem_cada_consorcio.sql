-- Migração 0016 (12/12/2026): nasce a tabela cidades_que_compoem_cada_consorcio, o passo 4 do desenho de 11/12/2026.
--
-- O consórcio público é um órgão com CNPJ próprio formado por duas cidades ou mais, e a tabela orgao guarda dele uma
-- cidade só, a da sede (orgao.ibge). Esta tabela guarda as cidades que o compõem: uma linha por par consórcio e cidade,
-- com de onde a ligação veio e a data do contrato mais recente entre os dois. A decisão do Ramon de 11/12/2026 é que o
-- consórcio é alvo para vender todos os produtos que se vendem para cidades ("9- Mas o consórcio de cidades, que eu
-- saiba, não é um alvo para um produto específico, e sim um alvo para vender todos os produtos que possam ser vendidos
-- para 'cidades'"), e é esta tabela que diz quais cidades estão atrás de cada consórcio.
--
-- Quem a preenche são duas operações da função do banco (contato/cidades_do_consorcio.py). consorcios.gravar_cidades
-- recebe os pares que o leitor dos contratos do TCE-MG tira dos arquivos já baixados no Mac
-- (contato/fontes/tce_mg_consorcios.py): a cidade de Minas que tem contrato com o consórcio, de rateio ou outro, e são
-- esses os dois primeiros valores de de_onde_veio. consorcios.gravar_cidades_pelo_portal tira os pares da própria
-- tabela publicacao: a cidade que publicou no Portal Nacional contrato ou empenho com o consórcio como fornecedor
-- (publicacao.fornecedor_cnpj) compõe o consórcio, e são esses os dois últimos valores, que cobrem o Brasil inteiro. O
-- contrato de rateio, nas duas fontes, vale mais do que outro contrato. A tabela nasce vazia. Nenhuma linha de orgao, municipio nem publicacao é copiada, apagada ou regravada. O usuário
-- restrito da função do banco precisa de SELECT, INSERT e UPDATE nela, como tem em orgao, e essa concessão é feita fora
-- da migração, como nas tabelas anteriores. O caminho de volta está em
-- contato/migrations/volta/0016_cidades_que_compoem_cada_consorcio.sql.

CREATE TABLE cidades_que_compoem_cada_consorcio (
  cnpj_do_consorcio TEXT NOT NULL REFERENCES orgao (cnpj),    -- o consórcio, que está em orgao com tipo consorcio
  ibge_da_cidade TEXT NOT NULL REFERENCES municipio (ibge),   -- uma cidade que compõe o consórcio
  de_onde_veio TEXT NOT NULL CHECK (de_onde_veio IN ('contrato_de_rateio_no_tce_mg', 'outro_contrato_no_tce_mg',
                                                     'contrato_de_rateio_no_portal', 'outro_contrato_no_portal')),
  contrato_mais_recente_em TEXT CHECK (contrato_mais_recente_em IS NULL OR contato_data_valida(contrato_mais_recente_em)),
  lido_em TEXT NOT NULL CHECK (lido_em IS NULL OR contato_hora_valida(lido_em)),
  PRIMARY KEY (cnpj_do_consorcio, ibge_da_cidade)
);

-- A pergunta "quais consórcios esta cidade compõe" lê pela cidade, e a chave primária só serve à pergunta pelo consórcio.
CREATE INDEX cidades_que_compoem_cada_consorcio_por_cidade ON cidades_que_compoem_cada_consorcio (ibge_da_cidade);
