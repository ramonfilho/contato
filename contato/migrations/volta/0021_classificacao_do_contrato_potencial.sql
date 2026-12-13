-- Volta da migração 0021 (12/12/2026): apaga a tabela classificacao_do_contrato_potencial.
--
-- A tabela só guarda a leitura do objeto, e nenhuma outra tabela aponta para ela. Apagar a tabela apaga as
-- classificações gravadas nela, e a publicacao e a contrato_potencial ficam como estavam. Para ter as classificações de
-- volta depois da ida de novo, a carga roda outra vez a partir das respostas guardadas.

DROP TABLE classificacao_do_contrato_potencial;
