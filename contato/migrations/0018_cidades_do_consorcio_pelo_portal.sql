-- Migração 0018 (12/12/2026): a coluna de_onde_veio de cidades_que_compoem_cada_consorcio passa a aceitar as duas fontes
-- do Portal Nacional, contrato_de_rateio_no_portal e outro_contrato_no_portal.
--
-- A tabela nasceu na 0016 com a lista fechada de de_onde_veio em dois valores, os do leitor dos contratos do TCE-MG
-- (contrato_de_rateio_no_tce_mg e outro_contrato_no_tce_mg), que só cobre cidade de Minas. A segunda fonte é a própria
-- tabela publicacao: a cidade que publicou no Portal Nacional contrato ou empenho com o consórcio como fornecedor
-- (publicacao.fornecedor_cnpj) compõe o consórcio, e essa fonte cobre o Brasil inteiro. Quem grava esses pares é a
-- operação consorcios.gravar_cidades_pelo_portal da função do banco (contato/cidades_do_consorcio.py), chamada em
-- fatias pelo job contato/jobs/carga_cidades_dos_consorcios.py no fim da carga mensal da Receita. O contrato de
-- rateio, nas duas fontes, vale mais do que outro contrato.
--
-- A lista fechada é a conferência que a 0016 escreveu junto da coluna, sem nome próprio, e o Postgres a chamou de
-- cidades_que_compoem_cada_consorcio_de_onde_veio_check. A 0016 já está aplicada na nuvem (versão 17), então a lista
-- muda aqui, numa migração nova, e não no texto dela. Nenhuma linha é copiada, apagada nem regravada, e orgao,
-- municipio e publicacao não são tocadas. As permissões já concedidas na tabela continuam valendo. O caminho de volta
-- está em contato/migrations/volta/0018_cidades_do_consorcio_pelo_portal.sql.

ALTER TABLE cidades_que_compoem_cada_consorcio DROP CONSTRAINT cidades_que_compoem_cada_consorcio_de_onde_veio_check;

ALTER TABLE cidades_que_compoem_cada_consorcio ADD CONSTRAINT cidades_que_compoem_cada_consorcio_de_onde_veio_check
  CHECK (de_onde_veio IN ('contrato_de_rateio_no_tce_mg', 'outro_contrato_no_tce_mg',
                          'contrato_de_rateio_no_portal', 'outro_contrato_no_portal'));
