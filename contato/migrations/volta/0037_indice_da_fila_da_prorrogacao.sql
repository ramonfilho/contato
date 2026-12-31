-- O caminho de volta da migração 0037 (31/12/2026): sai o índice da fila da conferência de prorrogação.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations). Para voltar atrás na nuvem, o
-- texto daqui entra como a migração seguinte. Sem o índice, a operação prorrogacoes.a_conferir devolve as mesmas linhas, mas volta a passar
-- dos 15 segundos da função do banco. Nenhuma linha muda.

DROP INDEX IF EXISTS idx_publicacao_fila_da_prorrogacao;
