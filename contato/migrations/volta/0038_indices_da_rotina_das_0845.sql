-- O caminho de volta da migração 0038 (31/12/2026): saem os dois índices da rotina das 08:45.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations). Para voltar atrás na nuvem, o
-- texto daqui entra como a migração seguinte. Sem os índices, situacao_do_orgao.consultar, situacao_do_orgao.orgaos_com_potencial e
-- compras_abertas.a_conferir devolvem as mesmas linhas, mas voltam a passar perto dos 15 segundos da função do banco. Nenhuma linha muda.

DROP INDEX IF EXISTS idx_publicacao_orgao_fora_da_chave;
DROP INDEX IF EXISTS idx_publicacao_compra_em_aberto;
