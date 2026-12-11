-- Migração 0012 (11/12/2026): saem as 10 tabelas vazias do envio de mensagens, da venda e do Instagram.
--
-- As 10 tabelas nasceram na migração 0001 para sistemas que ainda não foram desenhados: varredura, post_instagram,
-- oportunidade, conta_envio, mensagem, resposta, bloqueio, nao_contatar, interacao_instagram e seguidores_dia. Em
-- 11/12/2026 todas tinham 0 linhas no banco da venda, e nenhum programa agendado lia ou gravava nelas. Cada sistema
-- cria a própria tabela quando for desenhado.
--
-- A trava: a migração só apaga tabela vazia. Se uma das 10 tiver uma linha, o bloco levanta erro, a transação da
-- migração volta atrás e o banco fica como estava.
--
-- Saem junto o que só existia por causa delas: a visão gargalo (lia oportunidade), o gatilho da tabela porta que
-- apagava a resposta solta (sem a tabela resposta, todo apagamento em porta falharia) e as duas funções dos gatilhos.
-- Nenhuma linha de nenhuma tabela é apagada, e a publicacao não é tocada.

DO $$
DECLARE
  nome TEXT;
  linhas BIGINT;
BEGIN
  FOREACH nome IN ARRAY ARRAY['varredura', 'post_instagram', 'oportunidade', 'conta_envio', 'mensagem', 'resposta',
                              'bloqueio', 'nao_contatar', 'interacao_instagram', 'seguidores_dia'] LOOP
    EXECUTE format('SELECT COUNT(*) FROM %I', nome) INTO linhas;
    IF linhas > 0 THEN
      RAISE EXCEPTION 'a migracao 0012 so apaga tabela vazia: a tabela % tem % linhas', nome, linhas;
    END IF;
  END LOOP;
END $$;

DROP VIEW gargalo;
DROP TRIGGER porta_apaga_resposta_solta ON porta;
DROP FUNCTION porta_apaga_resposta_solta();

DROP TABLE seguidores_dia;
DROP TABLE interacao_instagram;
DROP TABLE post_instagram;
DROP TABLE varredura;
DROP TABLE bloqueio;
ALTER TABLE mensagem DROP CONSTRAINT mensagem_resposta_id_fkey;
DROP TABLE resposta;
DROP TABLE mensagem;
DROP TABLE conta_envio;
DROP TABLE nao_contatar;
DROP TABLE oportunidade;

DROP FUNCTION resposta_porta_da_mensagem();
