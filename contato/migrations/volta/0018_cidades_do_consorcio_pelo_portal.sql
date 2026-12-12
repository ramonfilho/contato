-- O caminho de volta da migração 0018 (12/12/2026): a coluna de_onde_veio de cidades_que_compoem_cada_consorcio volta
-- à lista fechada da versão 17, só com os dois valores do TCE-MG.
--
-- Este arquivo não é uma migração e o db.py não o aplica (ele fica numa pasta abaixo de contato/migrations, que o
-- db.listar_migracoes não lê). Para voltar atrás na nuvem, o texto daqui entra como a migração seguinte, numa PR que
-- também tira do código a operação consorcios.gravar_cidades_pelo_portal e o job carga_cidades_dos_consorcios. O
-- teste test_migracao_0018_vai_e_volta roda este arquivo depois da 0018 e confere que a conferência recusa os dois
-- valores do Portal de novo.
--
-- A volta apaga os pares que vieram do Portal Nacional, porque a conferência antiga não os aceita, e mais nada: o par
-- que veio do TCE-MG fica, e nenhuma linha de orgao, de municipio nem de publicacao sai.

DELETE FROM cidades_que_compoem_cada_consorcio
 WHERE de_onde_veio IN ('contrato_de_rateio_no_portal', 'outro_contrato_no_portal');

ALTER TABLE cidades_que_compoem_cada_consorcio DROP CONSTRAINT cidades_que_compoem_cada_consorcio_de_onde_veio_check;

ALTER TABLE cidades_que_compoem_cada_consorcio ADD CONSTRAINT cidades_que_compoem_cada_consorcio_de_onde_veio_check
  CHECK (de_onde_veio IN ('contrato_de_rateio_no_tce_mg', 'outro_contrato_no_tce_mg'));
