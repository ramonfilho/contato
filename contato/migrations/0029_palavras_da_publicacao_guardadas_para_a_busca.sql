-- sem_transacao
-- Migração 0029 (20/12/2026, número provisório: a fila renumera na publicação): as palavras do objeto de cada publicação guardadas numa
-- tabela ao lado, para a busca de compra e contrato parecidos (contato/compra_parecida_na_captacao.py) não refazer a normalização do
-- objeto na hora e não ler a linha larga da publicacao para achar as candidatas.
--
-- Critério do Ramon, 20/12/2026: "uma busca deve levar até 2 segundos. Preferencialmente menos de 1 segundo." e "Ganho barato em termos
-- de tempo e custo a gente aplica agora. Se puder ser menos que 0,6, melhor ainda. O objetivo é instantaneo se der."
-- O que guarda: uma linha por publicação (a mesma chave fonte e chave_origem). A linha que a busca pode devolver (não cancelada, de
--   município, federal ou do Tribunal de Contas de Minas, o mesmo filtro da busca) leva a data da busca (a publicação, ou a assinatura
--   quando não há publicação) e o vetor de palavras, que é a mesma expressão do índice da 0028. A linha que a busca nunca devolve fica só
--   com a chave, para o gatilho e o preenchimento nunca brigarem por ela (abaixo).
-- Quem mantém: três gatilhos na publicacao. Inserir grava a linha daqui, mudar o objeto, a data, o cancelamento, a esfera ou a chave
--   refaz a linha, apagar apaga, e esvaziar a publicacao esvazia esta. A gravação que só repete os mesmos valores (o reenvio do dia) não
--   chama a função, porque o WHEN do gatilho de mudança compara os valores antes de chamá-la.
-- O índice da 0028 fica: a raridade das palavras (o peso de cada uma) continua saindo dele, sobre todas as linhas da publicacao.
-- O vetor vai sem as posições das palavras (strip): a busca só pergunta se a palavra está no objeto, e sem as posições a linha fica 20%
--   menor (650 MB em vez de 820 MB nas 3,4 milhões de linhas de teste).
-- Sem travar a escrita: os gatilhos nascem antes do preenchimento, e por isso a linha gravada durante o preenchimento já entra pelo
--   gatilho. O preenchimento lê a publicacao numa consulta só, sem trava na escrita, e grava em lotes, cada lote na própria transação.
--   O gatilho sempre grava (insere ou refaz), e o preenchimento só insere o que ainda falta (ON CONFLICT DO NOTHING): quando os dois
--   chegam à mesma chave, fica a versão do gatilho, que é a mais nova. Os índices nascem depois, com CREATE INDEX CONCURRENTLY.
-- Rodar de novo não muda nada: IF NOT EXISTS na tabela e nos índices, OR REPLACE na função e nos gatilhos, o preenchimento terminado
--   deixa um comentário na tabela e não roda de novo, e o índice que ficou pela metade (inválido, de uma rodada que caiu) é refeito.
-- Tempo e espaço medidos nas 3,4 milhões de linhas de teste: estão na descrição da PR que trouxe esta migração.

CREATE TABLE IF NOT EXISTS palavras_da_publicacao (
  fonte TEXT NOT NULL,          -- com chave_origem, a publicação (a chave de publicacao, sem chave estrangeira: o gatilho de apagar faz o papel dela)
  chave_origem TEXT NOT NULL,
  data TEXT,                    -- coalesce(publicada_em, assinada_em), só na linha que a busca pode devolver
  vetor TSVECTOR,               -- strip(to_tsvector('portuguese', normaliza_busca(objeto))), só na linha que a busca pode devolver
  PRIMARY KEY (fonte, chave_origem)
);

-- A função roda com os direitos do dono (SECURITY DEFINER), que é quem aplica a migração e é dono desta tabela: o usuário restrito da carga
-- grava na publicacao sem ganhar escrita aqui, e a carga do dia não cai por falta de permissão enquanto a migração roda. O search_path
-- dela fica preso ao esquema da migração (com pg_temp por último), no DO logo abaixo.
CREATE OR REPLACE FUNCTION guarda_palavras_da_publicacao() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER AS $$
BEGIN
  IF TG_OP = 'TRUNCATE' THEN
    TRUNCATE palavras_da_publicacao;
    RETURN NULL;
  END IF;
  IF TG_OP = 'DELETE' THEN
    DELETE FROM palavras_da_publicacao WHERE fonte = OLD.fonte AND chave_origem = OLD.chave_origem;
    RETURN NULL;
  END IF;
  IF TG_OP = 'UPDATE' THEN
    IF OLD.fonte <> NEW.fonte OR OLD.chave_origem <> NEW.chave_origem THEN
      DELETE FROM palavras_da_publicacao WHERE fonte = OLD.fonte AND chave_origem = OLD.chave_origem;
    END IF;
  END IF;
  IF NEW.cancelada = 0 AND (NEW.esfera IN ('M', 'F') OR NEW.fonte = 'tce_mg') THEN
    INSERT INTO palavras_da_publicacao (fonte, chave_origem, data, vetor)
    VALUES (NEW.fonte, NEW.chave_origem, coalesce(NEW.publicada_em, NEW.assinada_em),
            strip(to_tsvector('portuguese', normaliza_busca(NEW.objeto))))
    ON CONFLICT (fonte, chave_origem) DO UPDATE SET data = EXCLUDED.data, vetor = EXCLUDED.vetor;
  ELSE
    INSERT INTO palavras_da_publicacao (fonte, chave_origem) VALUES (NEW.fonte, NEW.chave_origem)
    ON CONFLICT (fonte, chave_origem) DO UPDATE SET data = NULL, vetor = NULL;
  END IF;
  RETURN NULL;
END $$;

DO $$
BEGIN
  EXECUTE format('ALTER FUNCTION guarda_palavras_da_publicacao() SET search_path = %I, pg_temp', current_schema());
END $$;

CREATE OR REPLACE TRIGGER palavras_da_publicacao_ao_inserir_ou_apagar AFTER INSERT OR DELETE ON publicacao
  FOR EACH ROW EXECUTE FUNCTION guarda_palavras_da_publicacao();

CREATE OR REPLACE TRIGGER palavras_da_publicacao_ao_mudar
  AFTER UPDATE OF fonte, chave_origem, objeto, cancelada, esfera, publicada_em, assinada_em ON publicacao
  FOR EACH ROW WHEN (OLD.fonte IS DISTINCT FROM NEW.fonte OR OLD.chave_origem IS DISTINCT FROM NEW.chave_origem
                     OR OLD.objeto IS DISTINCT FROM NEW.objeto OR OLD.cancelada IS DISTINCT FROM NEW.cancelada
                     OR OLD.esfera IS DISTINCT FROM NEW.esfera OR OLD.publicada_em IS DISTINCT FROM NEW.publicada_em
                     OR OLD.assinada_em IS DISTINCT FROM NEW.assinada_em)
  EXECUTE FUNCTION guarda_palavras_da_publicacao();

CREATE OR REPLACE TRIGGER palavras_da_publicacao_ao_esvaziar AFTER TRUNCATE ON publicacao
  FOR EACH STATEMENT EXECUTE FUNCTION guarda_palavras_da_publicacao();

-- O preenchimento das linhas que já existem, em dois passos, para a tabela sair gravada na ordem da data (a mais antiga primeiro). A
-- busca lê as candidatas da mais nova para a mais velha, e com as linhas de datas vizinhas lado a lado no disco essa leitura anda em
-- sequência em vez de saltar pela tabela inteira (o pedido de farmácia, nas 3,4 milhões de linhas: 9,8 s com a tabela na ordem da chave e
-- 0,9 s na ordem da data, os dois com o disco frio).
-- Passo 1: uma cópia de trabalho, sem diário (UNLOGGED), com o vetor de cada publicação já na ordem da data. É uma consulta só, que lê a
--   publicacao sem travar a escrita, e a CREATE TABLE AS é tudo ou nada: se cair, a rodada seguinte faz de novo. Depois do passo 2 a
--   tabela das palavras leva o comentário 'preenchida pela migração 0029', e aí a cópia nasce vazia.
CREATE UNLOGGED TABLE IF NOT EXISTS palavras_da_publicacao_ordenada AS
  SELECT p.fonte, p.chave_origem,
         CASE WHEN p.cancelada = 0 AND (p.esfera IN ('M', 'F') OR p.fonte = 'tce_mg') THEN coalesce(p.publicada_em, p.assinada_em) END AS data,
         CASE WHEN p.cancelada = 0 AND (p.esfera IN ('M', 'F') OR p.fonte = 'tce_mg')
              THEN strip(to_tsvector('portuguese', normaliza_busca(p.objeto))) END AS vetor
  FROM publicacao p
  WHERE obj_description('palavras_da_publicacao'::regclass, 'pg_class') IS DISTINCT FROM 'preenchida pela migração 0029'
  ORDER BY 3 NULLS FIRST, 1, 2;

-- Passo 2: a cópia entra na tabela das palavras em lotes de 500 páginas (perto de 20 mil linhas), na ordem em que está gravada, e cada
--   lote na própria transação (o COMMIT dentro do DO vale porque a migração sem transação roda cada declaração em autocommit). A chave
--   que o gatilho já gravou fica como está (ON CONFLICT DO NOTHING): a versão do gatilho é a mais nova. Se a rodada cair no meio, a
--   seguinte refaz os lotes, e o que já entrou é pulado.
DO $$
DECLARE
  paginas BIGINT;
  inicio BIGINT := 0;
BEGIN
  IF obj_description('palavras_da_publicacao'::regclass, 'pg_class') IS NOT DISTINCT FROM 'preenchida pela migração 0029' THEN
    RETURN;
  END IF;
  paginas := pg_relation_size('palavras_da_publicacao_ordenada') / current_setting('block_size')::BIGINT;
  WHILE inicio < paginas LOOP
    INSERT INTO palavras_da_publicacao (fonte, chave_origem, data, vetor)
    SELECT o.fonte, o.chave_origem, o.data, o.vetor FROM palavras_da_publicacao_ordenada o
    WHERE o.ctid >= format('(%s,0)', inicio)::tid AND o.ctid < format('(%s,0)', inicio + 500)::tid
    ON CONFLICT (fonte, chave_origem) DO NOTHING;
    inicio := inicio + 500;
    COMMIT;
  END LOOP;
  COMMENT ON TABLE palavras_da_publicacao IS 'preenchida pela migração 0029';
END $$;

DROP TABLE IF EXISTS palavras_da_publicacao_ordenada;

DO $$
DECLARE
  invalido TEXT;
BEGIN
  FOR invalido IN SELECT c.relname FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid
                  WHERE c.relname IN ('idx_palavras_da_publicacao_vetor', 'idx_palavras_da_publicacao_data')
                    AND c.relnamespace = current_schema()::regnamespace AND NOT i.indisvalid LOOP
    EXECUTE format('DROP INDEX %I', invalido);
  END LOOP;
END $$;

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_palavras_da_publicacao_vetor
  ON palavras_da_publicacao USING gin (vetor) WHERE vetor IS NOT NULL;

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_palavras_da_publicacao_data
  ON palavras_da_publicacao (data DESC, chave_origem) WHERE vetor IS NOT NULL;

ANALYZE palavras_da_publicacao;
