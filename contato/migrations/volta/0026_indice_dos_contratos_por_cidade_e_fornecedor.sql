-- O caminho de volta da migração 0026 (15/12/2026): sai o índice dos contratos por cidade, fornecedor e assinatura.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations, que o
-- db.listar_migracoes não lê). Para voltar atrás na nuvem, o texto daqui entra como a migração seguinte. Sem o índice,
-- a busca do contrato de órgão sem CNPJ lê todas as publicações da cidade, e numa cidade grande passa do teto do banco.

DROP INDEX idx_publicacao_contrato_por_cidade_fornecedor_e_assinatura;
