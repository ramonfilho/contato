-- Migração 0033 (23/12/2026, número provisório: a fila renumera): as tabelas do índice próprio da busca de compra parecida.
--
-- O problema medido: no banco de 1 GB a busca em outros órgãos lê de 4 a 5 mil páginas soltas do disco por pedido, e o banco a cancela
--   no teto de 8 s. O índice próprio guarda, para cada palavra e bloco de dias, as posições das publicações que têm a palavra, uma ao lado
--   da outra, e a busca passa a ler algumas centenas de páginas.
-- O que esta migração faz: só cria tabelas vazias, os gatilhos que anotam a publicação que mudou, e a linha de controle. Ela não lê a
--   publicacao e não monta nada. Quem monta é o job contato/jobs/indice_da_busca.py, com freio de disco, e até ele terminar a busca segue
--   pelo caminho da migração 0029.
-- Os lados: a base inteira é montada no lado 1 ou no 2, e as novidades (o que mudou depois da montagem) no 3 ou no 4. O job grava sempre no
--   lado parado e troca o número na linha de controle no fim, na mesma transação. Quem está buscando continua lendo o lado antigo.
-- indice_da_busca_fila: uma linha por publicação que mudou desde a última rodada. A coluna vez muda a cada anotação, e o job só tira da
--   fila a linha com a vez que ele leu, então a mudança que chega no meio da rodada fica para a seguinte.

CREATE TABLE IF NOT EXISTS indice_da_busca_controle (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  base INTEGER CHECK (base IN (1, 2)),              -- o lado da base em uso (vazio: ainda não montada)
  novidade INTEGER CHECK (novidade IN (3, 4)),      -- o lado das novidades em uso (vazio: nenhuma desde a montagem)
  base_montada_em TEXT,
  novidade_em TEXT
);
INSERT INTO indice_da_busca_controle (id) VALUES (1) ON CONFLICT (id) DO NOTHING;

CREATE SEQUENCE IF NOT EXISTS indice_da_busca_vez;
CREATE TABLE IF NOT EXISTS indice_da_busca_fila (
  fonte TEXT NOT NULL,
  chave_origem TEXT NOT NULL,
  vez BIGINT NOT NULL,
  PRIMARY KEY (fonte, chave_origem)
);

DO $$
DECLARE
  lado INTEGER;
BEGIN
  FOR lado IN 1..4 LOOP
    -- palavra: a primeira letra diz a lista. r = o radical está no vetor da 0029 (escolhe a candidata), s = o radical sai das formas
    -- (dá a nota), f = a forma exata (dá a nota cheia). n < 0 quer dizer a mesma lista do radical, sem repetir as posições.
    EXECUTE format('CREATE TABLE IF NOT EXISTS indice_da_busca_palavra_%s (palavra TEXT COLLATE "C" NOT NULL, bloco INTEGER NOT NULL, '
                   'n INTEGER NOT NULL, posicoes BYTEA NOT NULL, PRIMARY KEY (palavra, bloco))', lado);
    EXECUTE format('CREATE TABLE IF NOT EXISTS indice_da_busca_posicao_%s (bloco INTEGER NOT NULL, pos INTEGER NOT NULL, compra BIGINT NOT NULL, fonte TEXT NOT NULL, '
                   'chave_origem TEXT NOT NULL, PRIMARY KEY (bloco, pos))', lado);
    -- Um valor por posição em cada coluna de bytes: tipo com 1 byte (o grupo vezes 2, mais 1 no contrato e mais 8 na que a base já tinha), momento e chave com 8.
    EXECUTE format('CREATE TABLE IF NOT EXISTS indice_da_busca_bloco_%s (bloco INTEGER PRIMARY KEY, n INTEGER NOT NULL, dias INTEGER[] NOT NULL, '
                   'inicios INTEGER[] NOT NULL, tipo BYTEA NOT NULL, momento BYTEA NOT NULL, chave BYTEA NOT NULL)', lado);
    -- Sem compressão, para a busca ler só o pedaço da posição que ela quer.
    EXECUTE format('ALTER TABLE indice_da_busca_bloco_%s ALTER tipo SET STORAGE EXTERNAL, ALTER momento SET STORAGE EXTERNAL, '
                   'ALTER chave SET STORAGE EXTERNAL', lado);
    -- Onde estão as publicações de cada compra: 22 bytes por publicação (compra, momento, bloco e posição), em ordem de compra, com umas 80
    -- por linha. A busca acha a linha pela maior primeira que não passa da compra procurada.
    EXECUTE format('CREATE TABLE IF NOT EXISTS indice_da_busca_compra_%s (primeira BIGINT PRIMARY KEY, onde BYTEA NOT NULL)', lado);
    -- Quantas publicações têm a palavra. No lado das novidades, só as que a base não tinha.
    EXECUTE format('CREATE TABLE IF NOT EXISTS indice_da_busca_raridade_%s (palavra TEXT COLLATE "C" PRIMARY KEY, df INTEGER NOT NULL)', lado);
  END LOOP;
  FOR lado IN 3..4 LOOP
    -- As posições da base que valem outra coisa agora: a publicação mudou e está nas novidades, ou saiu da busca.
    EXECUTE format('CREATE TABLE IF NOT EXISTS indice_da_busca_trocada_%s (bloco INTEGER PRIMARY KEY, mapa BYTEA NOT NULL)', lado);
  END LOOP;
END $$;

CREATE OR REPLACE FUNCTION anota_mudanca_no_indice_da_busca() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER AS $$
BEGIN
  IF TG_OP IN ('UPDATE', 'DELETE') THEN
    INSERT INTO indice_da_busca_fila (fonte, chave_origem, vez) VALUES (OLD.fonte, OLD.chave_origem, nextval('indice_da_busca_vez'))
    ON CONFLICT (fonte, chave_origem) DO UPDATE SET vez = EXCLUDED.vez;
  END IF;
  IF TG_OP = 'INSERT' OR (TG_OP = 'UPDATE' AND (OLD.fonte <> NEW.fonte OR OLD.chave_origem <> NEW.chave_origem)) THEN
    INSERT INTO indice_da_busca_fila (fonte, chave_origem, vez) VALUES (NEW.fonte, NEW.chave_origem, nextval('indice_da_busca_vez'))
    ON CONFLICT (fonte, chave_origem) DO UPDATE SET vez = EXCLUDED.vez;
  END IF;
  RETURN NULL;
END $$;

-- Esvaziar a publicacao desliga o índice, e a busca volta ao caminho da 0029 até a montagem seguinte.
CREATE OR REPLACE FUNCTION desliga_o_indice_da_busca() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER AS $$
BEGIN
  UPDATE indice_da_busca_controle SET base = NULL, novidade = NULL WHERE id = 1;
  RETURN NULL;
END $$;

DO $$
BEGIN
  EXECUTE format('ALTER FUNCTION anota_mudanca_no_indice_da_busca() SET search_path = %I, pg_temp', current_schema());
  EXECUTE format('ALTER FUNCTION desliga_o_indice_da_busca() SET search_path = %I, pg_temp', current_schema());
END $$;

CREATE OR REPLACE TRIGGER indice_da_busca_ao_inserir_ou_apagar AFTER INSERT OR DELETE ON publicacao
  FOR EACH ROW EXECUTE FUNCTION anota_mudanca_no_indice_da_busca();

CREATE OR REPLACE TRIGGER indice_da_busca_ao_mudar
  AFTER UPDATE OF fonte, chave_origem, objeto, cancelada, esfera, publicada_em, assinada_em, uf, etapa, chave_compra ON publicacao
  FOR EACH ROW WHEN (OLD.fonte IS DISTINCT FROM NEW.fonte OR OLD.chave_origem IS DISTINCT FROM NEW.chave_origem
                     OR OLD.objeto IS DISTINCT FROM NEW.objeto OR OLD.cancelada IS DISTINCT FROM NEW.cancelada
                     OR OLD.esfera IS DISTINCT FROM NEW.esfera OR OLD.publicada_em IS DISTINCT FROM NEW.publicada_em
                     OR OLD.assinada_em IS DISTINCT FROM NEW.assinada_em OR OLD.uf IS DISTINCT FROM NEW.uf
                     OR OLD.etapa IS DISTINCT FROM NEW.etapa OR OLD.chave_compra IS DISTINCT FROM NEW.chave_compra)
  EXECUTE FUNCTION anota_mudanca_no_indice_da_busca();

CREATE OR REPLACE TRIGGER indice_da_busca_ao_esvaziar AFTER TRUNCATE ON publicacao
  FOR EACH STATEMENT EXECUTE FUNCTION desliga_o_indice_da_busca();
