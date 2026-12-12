-- O caminho de volta da migração 0020 (12/12/2026): sai o índice dos contratos do Portal por órgão e assinatura.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations, que o
-- db.listar_migracoes não lê). Para voltar atrás na nuvem, o texto daqui entra como a migração seguinte. Sem o índice,
-- a comparação dos contratos do Tribunal volta a ler toda publicação de cada órgão da fatia.

DROP INDEX idx_publicacao_contrato_do_portal_por_orgao_e_assinatura;
