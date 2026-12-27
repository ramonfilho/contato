-- Desfaz a migração 0060 do banco do piloto de compras. Quem roda é o dono do banco: psql -v ON_ERROR_STOP=1 -f scripts/desfaz_a_migracao_0060.sql
-- Avisa quantas contas estão apagadas. A lista delas (usuario.apagada_em), o registro de acesso e o fim do teste FICAM no banco, com o que já tinham, e a regra
-- conta_apagada_nao_reabre continua recusando desbloquear uma delas ou dar senha a ela. A 0060 entra de novo por cima. Teste: tests/test_desfaz_a_0060.py
BEGIN;
DO $c$
DECLARE
  apagadas TEXT := (SELECT string_agg(id::text, ', ' ORDER BY id) FROM usuario WHERE apagada_em IS NOT NULL);
BEGIN
  IF apagadas IS NOT NULL THEN
    RAISE WARNING 'ha conta apagada, e ela continua apagada: usuario %. Sem a 0060 a tela a mostra como bloqueada, com o cargo no lugar do nome, e o banco recusa reabrir.', apagadas;
  END IF;
  RAISE WARNING 'enquanto a 0060 estiver fora, o registro de acesso nao grava e a linha com mais de 6 meses nao sai';
END $c$;
DROP POLICY le_no_fim_do_teste ON secretaria;
DROP TRIGGER guarda_do_fim_do_teste ON fim_do_teste;
DROP FUNCTION guarda_do_fim_do_teste();
DROP FUNCTION abrir_aviso_do_teste(INTEGER);
DROP FUNCTION anotar_aviso_do_teste(INTEGER, DATE, TEXT, TEXT);
DROP FUNCTION apagar_dados_do_teste(INTEGER, INTEGER, TEXT, TEXT[]);
DROP FUNCTION nomes_a_conferir(INTEGER);
DROP VIEW nome_digitado_na_compra;
DROP FUNCTION decidir_o_que_ficou(INTEGER, INTEGER, INTEGER, BOOLEAN);
DROP FUNCTION nomes_que_ficaram(INTEGER);
DROP FUNCTION apagar_conta(INTEGER, TEXT);
DROP FUNCTION trechos_do_que_ficou(INTEGER, TEXT);
DROP FUNCTION padrao_do_que_ficou(INTEGER, TEXT);
DROP FUNCTION trechos_do_nome(INTEGER, TEXT, TEXT, BOOLEAN, BOOLEAN);
DROP FUNCTION tirar_dos_textos(INTEGER, TEXT[], TEXT, BOOLEAN);
DROP FUNCTION nome_aparece_em(TEXT, TEXT);
DROP FUNCTION comeco_da_palavra(BOOLEAN);
DROP FUNCTION colunas_com_texto_da_compra();
DROP FUNCTION padrao_a_conferir(TEXT);
DROP FUNCTION padrao_do_nome(TEXT);
DROP FUNCTION padrao_das_palavras(TEXT);
DROP POLICY o_central_troca_a_senha_de_outro_central ON usuario;
REVOKE SELECT (apagada_em, ve_custo) ON usuario FROM compras_acesso;
DROP FUNCTION limpar_registro_de_acesso();
DROP POLICY ve_o_registro_de_quem_cuida ON registro_de_acesso;
DROP POLICY fora_do_papel_de_acesso_grava_e_le_o_registro ON registro_de_acesso;
DELETE FROM schema_version WHERE versao = 60;
COMMIT;
