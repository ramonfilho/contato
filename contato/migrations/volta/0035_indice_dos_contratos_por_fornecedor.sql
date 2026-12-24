-- O caminho de volta da migração 0035 (23/12/2026): sai o índice dos contratos por fornecedor e assinatura.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations). Para voltar atrás na nuvem, o
-- texto daqui entra como a migração seguinte. Sem o índice, a operação contratos.da_empresa_em_outros_orgaos recusa o pedido, e a aba de
-- fornecedores mostra só os contratos da própria prefeitura. Nenhuma linha muda.

DROP INDEX IF EXISTS idx_publicacao_contrato_por_fornecedor_e_assinatura;
