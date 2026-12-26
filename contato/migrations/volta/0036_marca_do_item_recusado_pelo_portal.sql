-- O caminho de volta da migração 0036 (25/12/2026): sai a marca do item que o Portal recusa. As marcas guardadas se perdem, e o resto da linha fica.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations). Para voltar atrás na nuvem, o texto
-- daqui entra como a migração seguinte, depois de o código parar de ler a coluna: as duas filas da conferência diária a usam na consulta.

ALTER TABLE publicacao DROP COLUMN recusa_do_portal;
