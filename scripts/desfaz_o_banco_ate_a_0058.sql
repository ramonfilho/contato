-- Desfaz as migrações 0059 a 0068 do banco do piloto de compras, e o banco volta para a 0058 (27/12/2026).
-- Quando usar: só enquanto nenhum pacote que usa as mudanças estiver no ar. Depois disso, a volta de um pacote deixa o banco como está, porque o que ele ganhou não atrapalha quem não usa.
-- Como rodar, com o dono do banco (compras_admin): psql -v ON_ERROR_STOP=1 --single-transaction -f scripts/desfaz_o_banco_ate_a_0058.sql
-- O que acontece: tudo numa transação. Se o banco não estiver na 0068, ou se uma tabela ou coluna nova já tiver dado, ele para e nada muda. O código publicado depois disto precisa
-- ter só as 58 migrações de antes: com as 68, a publicação seguinte sobe as dez de novo.
-- Como se prova: tests/test_banco_na_frente.py, que sobe, desfaz, compara com a 0058 e sobe outra vez.
DO $c$
DECLARE
  t TEXT;
  tem BOOLEAN;
BEGIN
  IF (SELECT max(versao) FROM schema_version) IS DISTINCT FROM 68 THEN
    RAISE EXCEPTION 'o banco nao esta na 0068: nada foi desfeito';
  END IF;
  FOREACH t IN ARRAY ARRAY['ficha_da_compra', 'registro_de_acesso', 'fim_do_teste', 'consulta_a_empresa', 'arquivo_da_liberacao', 'dotacao_do_orcamento', 'passado_da_compra',
                           'complemento_do_pedido', 'lote_das_compras_por_item', 'codigo_da_senha',
                           'usuario WHERE num_nonnulls(apagada_em, nome_que_ficou, cargo, matricula, portaria) > 0 OR homonimo_saiu',
                           'documento_do_processo WHERE vez_de IS NOT NULL OR voltas_sem_parte > 0', 'andamento_da_compra WHERE num_nonnulls(resposta, dia, numero, texto) > 0'] LOOP
    EXECUTE 'SELECT EXISTS (SELECT 1 FROM ' || t || ')' INTO tem;
    IF tem THEN
      RAISE EXCEPTION 'ja ha dado em %: nada foi desfeito', t;
    END IF;
  END LOOP;
END
$c$;

-- 0068
DROP FUNCTION limpar_codigos_da_senha();
DROP TABLE codigo_da_senha;
-- 0067
DROP TABLE palavra_das_compras, compra_do_item, lote_das_compras_por_item;
-- 0066 e 0063: a lista de campos da 0057 volta. O campo que ela não conhece para tudo aqui.
ALTER TABLE campo_da_compra DROP CONSTRAINT campo_da_compra_campo_check;
ALTER TABLE campo_da_compra ADD CONSTRAINT campo_da_compra_campo_check CHECK (campo IN ('responsavel', 'prazo', 'processo_no_sei'));
-- 0065 e 0064
DROP TABLE complemento_do_pedido, passado_da_compra, dotacao_do_orcamento;
-- 0063
DROP TABLE arquivo_da_liberacao;
ALTER TABLE andamento_da_compra DROP CONSTRAINT a_resposta_e_de_quem_libera, DROP COLUMN resposta, DROP COLUMN dia, DROP COLUMN numero, DROP COLUMN texto;
-- 0062
DROP FUNCTION compras_identifica_usuario(INTEGER, TEXT, TEXT, TEXT);
ALTER TABLE usuario DROP COLUMN cargo, DROP COLUMN matricula, DROP COLUMN portaria;
-- 0061
DROP TABLE consulta_a_empresa;
DROP TRIGGER trava_a_acao ON acao_na_pesquisa_de_precos;
DROP TRIGGER trava_o_anexo ON anexo_da_cotacao;
DROP TRIGGER trava_o_preco_achado ON precos_achados_do_item;
DROP FUNCTION trava_da_pesquisa_de_precos();
-- 0060
DROP POLICY le_no_fim_do_teste ON secretaria;
DROP POLICY o_central_troca_a_senha_de_outro_central ON usuario;
DROP VIEW nome_digitado_na_compra;
DROP TABLE fim_do_teste, registro_de_acesso;
DROP FUNCTION limpar_registro_de_acesso(), padrao_das_palavras(TEXT), padrao_do_nome(TEXT), padrao_a_conferir(TEXT), colunas_com_texto_da_compra(), comeco_da_palavra(BOOLEAN),
  nome_aparece_em(TEXT, TEXT), tirar_dos_textos(INTEGER, TEXT[], TEXT, BOOLEAN), trechos_do_nome(INTEGER, TEXT, TEXT, BOOLEAN, BOOLEAN), padrao_do_que_ficou(INTEGER, TEXT),
  trechos_do_que_ficou(INTEGER, TEXT), apagar_conta(INTEGER, TEXT), nomes_que_ficaram(INTEGER), decidir_o_que_ficou(INTEGER, INTEGER, INTEGER, BOOLEAN), guarda_do_fim_do_teste(),
  abrir_aviso_do_teste(INTEGER), anotar_aviso_do_teste(INTEGER, DATE, TEXT, TEXT), nomes_a_conferir(INTEGER), apagar_dados_do_teste(INTEGER, INTEGER, TEXT, TEXT[]);
ALTER TABLE usuario DROP CONSTRAINT conta_apagada_nao_reabre, DROP COLUMN apagada_em, DROP COLUMN homonimo_saiu, DROP COLUMN nome_que_ficou;
REVOKE SELECT (ve_custo) ON usuario FROM compras_acesso;
-- 0059
DROP TABLE ficha_da_compra;
DROP FUNCTION documentos_parados(TEXT);
ALTER TABLE documento_do_processo DROP CONSTRAINT a_vez_tem_prazo, DROP COLUMN vez_de, DROP COLUMN vez_ate, DROP COLUMN voltas_sem_parte;

DELETE FROM schema_version WHERE versao BETWEEN 59 AND 68;
