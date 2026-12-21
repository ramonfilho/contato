-- Migração 0032 (20/12/2026): a tabela do preço unitário homologado de cada item, lida do Portal Nacional de Contratações
-- Públicas (PNCP) pela API de dados abertos do governo federal.
--
-- Para que serve: até aqui nenhuma tabela nossa guarda preço por item. O Portal só era lido no nível da compra e do
-- contrato (a tabela publicacao). Esta tabela guarda, para cada item de compra que já teve vencedor, o que o órgão pagou
-- por unidade, a quantidade, a unidade de medida, o fornecedor, o órgão e o dia do resultado. Quem vai usar: a busca de pelo
-- menos 3 preços por item (item 4.1.2 da pesquisa de preços) e o "quem já vendeu" da cotação (item 4.4).
--
-- De onde vem: a consulta 3_consultarResultadoItensContratacoes_PNCP_14133 de dadosabertos.compras.gov.br traz, por dia, o
-- resultado de cada item (preço unitário homologado, quantidade, fornecedor, órgão, UF) e NÃO traz a descrição, a unidade de
-- medida nem o código do catálogo federal. Esses três vêm da consulta dos itens de cada compra (2.1_consultarItensContratacoes_
-- PNCP_14133_Id) e entram depois, na mesma linha, por isso são colunas vazias até a segunda leitura (detalhes_lidos_em).
--
-- A chave é o item mais o número do resultado (um item de registro de preços pode ter mais de um vencedor). Ler o mesmo dia
-- de novo atualiza a linha e nunca cria outra, e a segunda leitura não apaga a descrição já gravada.
--
-- Pessoa física: o CPF e o nome do fornecedor que é pessoa não entram (o Ramon e o CLAUDE.md do projeto proíbem dado
-- pessoal em arquivo de trabalho). A linha fica com tipo_do_fornecedor = pessoa_fisica e sem documento nem nome, como o
-- arquivo do Tribunal faz (fornecedor só quando o documento é CNPJ).

CREATE TABLE item_homologado_do_pncp (
  id_do_item_no_portal TEXT NOT NULL CHECK (id_do_item_no_portal ~ '^[0-9]+$'),   -- idCompraItem: o idCompra mais 5 dígitos do item
  sequencial_do_resultado INTEGER NOT NULL CHECK (sequencial_do_resultado >= 1),  -- sequencialResultado: 1 para o primeiro vencedor do item
  id_da_compra_no_portal TEXT NOT NULL CHECK (id_da_compra_no_portal ~ '^[0-9]+$'),  -- idCompra: o código da unidade, a modalidade, o número e o ano
  numero_de_controle_da_compra TEXT NOT NULL CHECK (numero_de_controle_da_compra <> ''),  -- numeroControlePNCPCompra, a chave_origem da publicacao
  numero_do_item INTEGER CHECK (numero_do_item IS NULL OR numero_do_item >= 1),  -- numeroItemPncp: a posição do item na compra
  cnpj_do_orgao TEXT CHECK (cnpj_do_orgao IS NULL OR cnpj_do_orgao ~ '^[0-9A-Z]{12}[0-9]{2}$'),  -- orgaoEntidadeCnpj
  codigo_da_unidade_do_orgao TEXT,                  -- unidadeOrgaoCodigoUnidade
  uf_do_orgao TEXT CHECK (uf_do_orgao IS NULL OR uf_do_orgao ~ '^[A-Z]{2}$'),  -- unidadeOrgaoUfSigla (MG para as compras de Minas)
  descricao_do_item TEXT,                           -- descricaoResumida da consulta dos itens da compra, vazio até a segunda leitura
  codigo_do_item_no_catalogo_federal INTEGER CHECK (codigo_do_item_no_catalogo_federal IS NULL OR codigo_do_item_no_catalogo_federal > 0),  -- codItemCatalogo (CATMAT ou CATSER), vazio quando o órgão não escolheu item do catálogo
  tipo_do_item TEXT CHECK (tipo_do_item IS NULL OR tipo_do_item IN ('material', 'servico')),  -- materialOuServico (M ou S)
  unidade_de_medida TEXT,                           -- unidadeMedida, como o órgão escreveu (Quilograma, Unidade)
  quantidade_homologada DOUBLE PRECISION CHECK (quantidade_homologada IS NULL OR quantidade_homologada >= 0),  -- quantidadeHomologada
  preco_unitario_homologado DOUBLE PRECISION NOT NULL CHECK (preco_unitario_homologado >= 0),  -- valorUnitarioHomologado, em reais, por unidade de medida
  valor_total_homologado DOUBLE PRECISION CHECK (valor_total_homologado IS NULL OR valor_total_homologado >= 0),  -- valorTotalHomologado
  tipo_do_fornecedor TEXT NOT NULL CHECK (tipo_do_fornecedor IN ('empresa', 'pessoa_fisica', 'estrangeiro', 'nao_informado')),  -- tipoPessoa PJ, PF, PE
  cnpj_do_fornecedor TEXT CHECK (cnpj_do_fornecedor IS NULL OR cnpj_do_fornecedor ~ '^[0-9A-Z]{12}[0-9]{2}$'),  -- niFornecedor, só quando é empresa
  nome_do_fornecedor TEXT,                          -- nomeRazaoSocialFornecedor, só quando é empresa
  situacao_do_resultado TEXT,                       -- situacaoCompraItemResultadoNome (Informado, Cancelado)
  em_moeda_estrangeira BOOLEAN NOT NULL DEFAULT FALSE,  -- moedaEstrangeiraId preenchido: o preço do órgão pode vir de outra moeda
  resultado_em TEXT NOT NULL CHECK (contato_data_valida(resultado_em)),  -- dataResultadoPncp, só o dia
  detalhes_lidos_em TEXT CHECK (detalhes_lidos_em IS NULL OR contato_hora_valida(detalhes_lidos_em)),  -- quando a consulta dos itens da compra preencheu a descrição
  lido_em TEXT NOT NULL CHECK (contato_hora_valida(lido_em)),  -- a primeira gravação
  atualizado_em TEXT NOT NULL CHECK (contato_hora_valida(atualizado_em)),  -- a última gravação
  PRIMARY KEY (id_do_item_no_portal, sequencial_do_resultado)
);

-- A busca de preços procura pelo código do catálogo, do dia mais novo para o mais velho.
CREATE INDEX idx_item_homologado_catalogo_dia ON item_homologado_do_pncp (codigo_do_item_no_catalogo_federal, resultado_em)
  WHERE codigo_do_item_no_catalogo_federal IS NOT NULL;
-- Minas na frente, e a conferência de um dia.
CREATE INDEX idx_item_homologado_uf_dia ON item_homologado_do_pncp (uf_do_orgao, resultado_em);
-- A fila da segunda leitura: a compra que ainda não teve a descrição lida.
CREATE INDEX idx_item_homologado_sem_detalhe ON item_homologado_do_pncp (id_da_compra_no_portal) WHERE detalhes_lidos_em IS NULL;
