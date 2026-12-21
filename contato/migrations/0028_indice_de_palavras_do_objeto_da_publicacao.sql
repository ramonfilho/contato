-- sem_transacao
-- Migração 0028 (20/12/2026, número provisório: a fila renumera na publicação): o índice de palavras do objeto da publicação, para a
-- busca de compra e contrato parecidos rodar dentro do banco da captação em menos de meio segundo, sem baixar nada do portal.
--
-- Critério do Ramon, 20/12/2026: "uma busca deve levar até 2 segundos. Preferencialmente menos de 1 segundo." e "Mas a gente já subiu
-- tudo. Ficaram vários dias subindo coisas no banco de dados. Por que vamos precisar subir tudo novamente?"
-- O que guarda: o índice GIN guarda, para cada palavra do objeto (sem acento, plural no singular, radical do dicionário português), a lista
--   das publicações que a têm. Ele é de expressão: nenhuma coluna nova, nenhuma linha reescrita, nenhum valor existente muda. A tabela
--   tinha 3,39 milhões de linhas e 2.341 MB (mais 1.006 MB de índices) em 20/12/2026, lida pelo perfil agentes.
-- Sem travar a escrita: CREATE INDEX CONCURRENTLY deixa a gravação das coletas seguir enquanto o índice se monta. Por isso o arquivo começa
--   por "-- sem_transacao" (contato/db.py, migrar roda cada declaração sozinha, sob a trava de escrita do esquema).
-- Todas as linhas entram, de qualquer fonte, etapa e ano: o corte de 2024 em diante fica na consulta, porque o índice parcial só tiraria uns
--   16% das linhas (medido em 20/12/2026 numa amostra de 2%: 84% das publicações são de 2024 em diante) e faria a contagem da raridade
--   das palavras (que usa o mesmo índice) mudar com o corte.
-- As duas funções dão o mesmo resultado das do banco do piloto de compras (migração 0013 de contato/migracoes_compras): sem acento e minúscula,
--   e o plural levado ao singular antes do dicionário. A captação não as tinha. Aqui a normaliza_busca leva o translate dentro dela em vez de
--   chamar a dobra_texto: o planejador do Postgres troca a função do índice pelo corpo dela, e com o search_path vazio do pg_dump a chamada
--   à dobra_texto não era achada (a cópia do banco dos testes caía por isso).
-- Rodar de novo não muda nada: OR REPLACE nas funções, IF NOT EXISTS no índice, e o índice que ficou pela metade (inválido, de uma
--   rodada que caiu) é refeito.

CREATE OR REPLACE FUNCTION dobra_texto(t TEXT) RETURNS TEXT LANGUAGE sql IMMUTABLE PARALLEL SAFE
AS $$ SELECT translate(t, 'ÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇáàâãäéèêëíìîïóòôõöúùûüçABCDEFGHIJKLMNOPQRSTUVWXYZ', 'aaaaaeeeeiiiiooooouuuucaaaaaeeeeiiiiooooouuuucabcdefghijklmnopqrstuvwxyz') $$;

CREATE OR REPLACE FUNCTION normaliza_busca(t TEXT) RETURNS TEXT LANGUAGE sql IMMUTABLE PARALLEL SAFE
AS $$ SELECT regexp_replace(regexp_replace(regexp_replace(regexp_replace(regexp_replace(regexp_replace(translate(t, 'ÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇáàâãäéèêëíìîïóòôõöúùûüçABCDEFGHIJKLMNOPQRSTUVWXYZ', 'aaaaaeeeeiiiiooooouuuucaaaaaeeeeiiiiooooouuuucabcdefghijklmnopqrstuvwxyz'),
        '([a-z]{2,})(oes|aes)\y', '\1ao', 'g'),
        '([a-z]{3,})ais\y', '\1al', 'g'),
        '([a-z]{3,})eis\y', '\1el', 'g'),
        '([a-z]{2,})ens\y', '\1em', 'g'),
        '([a-z]{3,}[aeo]r)es\y', '\1', 'g'),
        '([a-z]{3,}[aeiou])s\y', '\1', 'g') $$;

DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid
             WHERE c.relname = 'idx_publicacao_palavras_do_objeto' AND c.relnamespace = current_schema()::regnamespace AND NOT i.indisvalid) THEN
    DROP INDEX idx_publicacao_palavras_do_objeto;
  END IF;
END $$;

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_publicacao_palavras_do_objeto
  ON publicacao USING gin (to_tsvector('portuguese', normaliza_busca(objeto)));

-- O índice de expressão só ganha estatística de frequência das palavras depois de uma ANALYZE. A ANALYZE lê uma amostra, não trava a
-- escrita (trava só outra ANALYZE ou VACUUM da mesma tabela) e leva segundos nas 3,4 milhões de linhas.
ANALYZE publicacao;
