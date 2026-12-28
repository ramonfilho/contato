-- O documento aprovado não muda (28/12/2026). O PDF fica guardado como saiu, com a impressão digital dele, e na mesma linha ficam o nome, a função e a hora de quem pediu e de quem aprovou.
-- Documento aprovado é ato público: apagar a conta tira o cadastro da pessoa e o nome nos rascunhos, e o nome fica no que ela já assinou.
-- 1- A linha nasce no envio, com quem pediu e quem assina. A aprovação completa a linha, e a devolução a apaga, porque o devolvido volta a ser rascunho. O gatilho faz isso na mesma gravação.
-- 2- O arquivo entra depois (contato/documento_aprovado.py), uma vez só. Nenhum programa troca o arquivo nem os nomes de uma linha aprovada.
-- 3- A aprovação de antes desta migração ganha a linha com o nome de hoje, sem arquivo, e o primeiro download o guarda.
-- 4- A saída dos dados do teste apaga estas linhas, porque ela promete documentos sem nome.
-- A tabela não aponta para processo de propósito: a limpeza de textos da 0060 percorre toda tabela que aponta. As ligações caem junto, para a limpeza do dado de teste (0051) passar.
-- DESFAZER: DROP TABLE documento_aprovado CASCADE, DROP TRIGGER acompanha_o_documento ON andamento_da_compra, e as três funções da 0060 voltam ao texto dela.
CREATE TABLE documento_aprovado (
  id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  envio_id INTEGER NOT NULL REFERENCES andamento_da_compra (id) ON DELETE CASCADE,
  aprovacao_id INTEGER REFERENCES andamento_da_compra (id) ON DELETE CASCADE,          -- vazio enquanto espera a resposta
  tipo TEXT NOT NULL CHECK (tipo IN ('pedido', 'estudo_tecnico', 'mapa_de_precos', 'termo_de_referencia', 'requisicao', 'edital', 'minuta_do_contrato')),
  documento_id INTEGER REFERENCES documento_do_processo (id) ON DELETE CASCADE,         -- o pedido e o mapa de preços não têm
  ate_a_parte INTEGER NOT NULL DEFAULT 0,                                               -- a última parte escrita naquela hora: o texto até aqui é o que foi assinado
  pediu JSONB NOT NULL CHECK (pediu ->> 'nome' <> ''),                                  -- {conta, nome, cargo, matricula} de quem enviou. No pedido, de quem o abriu
  pediu_em TEXT NOT NULL,
  assina JSONB NOT NULL CHECK (assina ->> 'nome' <> ''),                                -- o responsável escrito na etapa ou, sem ele, quem enviou
  aprovou JSONB CHECK (aprovou ->> 'nome' <> ''),                                       -- no edital, quem registrou a autorização da autoridade
  aprovou_em TEXT,
  arquivo BYTEA CHECK (length(arquivo) BETWEEN 1 AND 4000000),
  impressao_digital TEXT,
  guardado_em TIMESTAMPTZ,
  CHECK ((aprovacao_id IS NULL) = (aprovou IS NULL) AND (aprovou IS NULL) = (aprovou_em IS NULL)),
  CHECK (arquivo IS NULL AND impressao_digital IS NULL OR aprovacao_id IS NOT NULL AND impressao_digital IS NOT DISTINCT FROM encode(sha256(arquivo), 'hex'))
);
CREATE UNIQUE INDEX um_documento_por_aprovacao ON documento_aprovado (aprovacao_id, tipo);
CREATE INDEX documento_aprovado_por_envio ON documento_aprovado (envio_id);
CREATE INDEX documento_aprovado_por_documento ON documento_aprovado (documento_id);

ALTER TABLE documento_aprovado ENABLE ROW LEVEL SECURITY;
CREATE POLICY ve_o_aprovado_da_compra_que_ve ON documento_aprovado FOR SELECT TO compras_acesso USING (EXISTS (SELECT 1 FROM andamento_da_compra a WHERE a.id = documento_aprovado.envio_id));
CREATE POLICY fora_do_papel_de_acesso_le_o_aprovado ON documento_aprovado FOR SELECT USING (current_user <> 'compras_acesso');
CREATE POLICY fora_do_papel_de_acesso_guarda_o_arquivo ON documento_aprovado FOR UPDATE
  USING (current_user <> 'compras_acesso' AND aprovacao_id IS NOT NULL AND arquivo IS NULL) WITH CHECK (arquivo IS NOT NULL);
GRANT SELECT ON documento_aprovado TO compras_acesso;

CREATE FUNCTION guarda_do_documento_aprovado() RETURNS TRIGGER LANGUAGE plpgsql SET search_path FROM CURRENT AS $c$
DECLARE
  antes documento_aprovado := OLD;
  depois documento_aprovado := NEW;
BEGIN
  depois.arquivo := NULL; depois.impressao_digital := NULL; depois.guardado_em := NULL;
  IF OLD.arquivo IS NOT NULL OR (OLD.aprovacao_id IS NOT NULL AND antes IS DISTINCT FROM depois) THEN
    RAISE EXCEPTION 'o documento aprovado nao muda';
  END IF;
  RETURN NEW;
END
$c$;
CREATE TRIGGER guarda_do_documento_aprovado BEFORE UPDATE ON documento_aprovado FOR EACH ROW EXECUTE FUNCTION guarda_do_documento_aprovado();

CREATE FUNCTION documentos_da_etapa(etapa TEXT) RETURNS TEXT[] LANGUAGE sql IMMUTABLE AS $c$
  SELECT CASE WHEN etapa = 'estudo-tecnico' THEN ARRAY['pedido', 'estudo_tecnico'] WHEN etapa = 'pesquisa-de-precos' THEN ARRAY['mapa_de_precos']
              WHEN etapa IN ('termo-de-referencia', 'requisicao') THEN ARRAY[replace(etapa, '-', '_')]
              WHEN etapa IN ('edital', 'aprovacoes', 'publicacao-e-disputa') THEN ARRAY['edital', 'minuta_do_contrato'] ELSE '{}' END
$c$;

CREATE FUNCTION pessoa_do_documento(conta INTEGER) RETURNS JSONB LANGUAGE sql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $c$
  SELECT jsonb_build_object('conta', u.id, 'nome', u.nome, 'cargo', u.cargo, 'matricula', u.matricula) FROM usuario u WHERE u.id = conta
$c$;
REVOKE EXECUTE ON FUNCTION pessoa_do_documento(INTEGER) FROM PUBLIC;

-- Entre o envio e a aprovação vale o cadastro de agora, a não ser que a conta tenha sido apagada no meio: aí fica quem assinou no envio.
CREATE FUNCTION quem_continua(no_envio JSONB, agora JSONB) RETURNS JSONB LANGUAGE sql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $c$
  SELECT CASE WHEN EXISTS (SELECT 1 FROM usuario u WHERE u.id = (no_envio ->> 'conta')::integer AND u.apagada_em IS NOT NULL AND u.nome = agora ->> 'nome') THEN no_envio ELSE agora END
$c$;
REVOKE EXECUTE ON FUNCTION quem_continua(JSONB, JSONB) FROM PUBLIC;

-- Quem pediu, quem assina e o texto de um documento naquela hora.
CREATE FUNCTION o_que_foi_assinado(compra INTEGER, qual TEXT, conta INTEGER, hora TEXT, OUT pediu JSONB, OUT pediu_em TEXT, OUT assina JSONB, OUT documento INTEGER, OUT parte INTEGER)
  LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $c$
DECLARE
  dono INTEGER := conta;
  escrito TEXT;
  iguais INTEGER[];
BEGIN
  pediu_em := hora;
  IF qual = 'pedido' THEN
    SELECT p.aberto_por, p.criado_em INTO dono, pediu_em FROM processo p WHERE p.id = compra;
  END IF;
  pediu := pessoa_do_documento(dono);
  assina := pediu;
  SELECT btrim(c.valor) INTO escrito FROM campo_da_compra c WHERE c.processo_id = compra AND c.campo = 'responsavel'
    AND c.etapa = CASE qual WHEN 'mapa_de_precos' THEN 'pesquisa-de-precos' WHEN 'minuta_do_contrato' THEN 'edital' ELSE replace(qual, '_', '-') END ORDER BY c.id DESC LIMIT 1;
  IF escrito <> '' THEN
    iguais := ARRAY(SELECT u.id FROM usuario u WHERE lower(btrim(u.nome)) = lower(escrito) AND u.prefeitura_id = (SELECT x.prefeitura_id FROM usuario x WHERE x.id = conta));
    assina := CASE WHEN cardinality(iguais) = 1 THEN pessoa_do_documento(iguais[1]) ELSE '{}'::jsonb END || jsonb_build_object('nome', escrito);
  END IF;
  SELECT d.id, COALESCE((SELECT max(p.id) FROM parte_do_documento p WHERE p.documento_id = d.id AND p.gravada_em <= hora), 0) INTO documento, parte
    FROM documento_do_processo d WHERE d.processo_id = compra AND d.tipo = qual AND d.comecou_em <= hora ORDER BY d.versao DESC LIMIT 1;
  parte := COALESCE(parte, 0);
END
$c$;
REVOKE EXECUTE ON FUNCTION o_que_foi_assinado(INTEGER, TEXT, INTEGER, TEXT) FROM PUBLIC;

CREATE FUNCTION acompanhar_o_documento(a andamento_da_compra) RETURNS VOID LANGUAGE plpgsql SECURITY DEFINER SET search_path FROM CURRENT AS $c$
DECLARE
  quais TEXT[] := documentos_da_etapa(a.etapa);
  d RECORD;
  q RECORD;
BEGIN
  IF a.acao <> 'aprovou' THEN
    DELETE FROM documento_aprovado x USING andamento_da_compra e WHERE e.id = x.envio_id AND e.processo_id = a.processo_id AND x.aprovacao_id IS NULL AND x.tipo = ANY (quais);
  END IF;
  IF a.acao = 'enviou' THEN
    INSERT INTO documento_aprovado (envio_id, tipo, documento_id, ate_a_parte, pediu, pediu_em, assina)
      SELECT a.id, t.tipo, f.documento, f.parte, f.pediu, f.pediu_em, f.assina FROM unnest(quais) WITH ORDINALITY t (tipo, n)
      CROSS JOIN LATERAL o_que_foi_assinado(a.processo_id, t.tipo, a.usuario_id, a.feito_em) f WHERE f.pediu IS NOT NULL ORDER BY t.n;
  ELSIF a.acao = 'aprovou' AND a.etapa = 'publicacao-e-disputa' THEN      -- os números do edital entraram: é outro arquivo, da mesma autorização
    INSERT INTO documento_aprovado (envio_id, aprovacao_id, tipo, documento_id, ate_a_parte, pediu, pediu_em, assina, aprovou, aprovou_em)
      SELECT DISTINCT ON (x.tipo) x.envio_id, a.id, x.tipo, f.documento, f.parte, x.pediu, x.pediu_em, x.assina, x.aprovou, x.aprovou_em
      FROM documento_aprovado x JOIN andamento_da_compra e ON e.id = x.envio_id CROSS JOIN LATERAL o_que_foi_assinado(a.processo_id, x.tipo, e.usuario_id, a.feito_em) f
      WHERE e.processo_id = a.processo_id AND x.aprovacao_id IS NOT NULL AND x.tipo = ANY (quais) ORDER BY x.tipo, x.id DESC;
  ELSIF a.acao = 'aprovou' AND (a.por = 'autoridade' OR a.por IN ('compras', 'aprovador') AND a.etapa <> 'aprovacoes') THEN
    FOR d IN SELECT x.id, x.tipo, x.pediu, x.assina, e.usuario_id, e.feito_em FROM documento_aprovado x JOIN andamento_da_compra e ON e.id = x.envio_id
             WHERE e.processo_id = a.processo_id AND x.aprovacao_id IS NULL AND x.tipo = ANY (quais) ORDER BY x.id LOOP
      SELECT * INTO q FROM o_que_foi_assinado(a.processo_id, d.tipo, d.usuario_id, a.feito_em);
      UPDATE documento_aprovado SET aprovacao_id = a.id, aprovou = pessoa_do_documento(a.usuario_id), aprovou_em = a.feito_em, documento_id = q.documento, ate_a_parte = q.parte,
        pediu = quem_continua(d.pediu, q.pediu), assina = quem_continua(d.assina, q.assina) WHERE id = d.id;
    END LOOP;
  END IF;
END
$c$;
REVOKE EXECUTE ON FUNCTION acompanhar_o_documento(andamento_da_compra) FROM PUBLIC;

CREATE FUNCTION acompanha_o_documento() RETURNS TRIGGER LANGUAGE plpgsql SECURITY DEFINER SET search_path FROM CURRENT AS $c$
BEGIN
  PERFORM acompanhar_o_documento(NEW);
  RETURN NULL;
END
$c$;
REVOKE EXECUTE ON FUNCTION acompanha_o_documento() FROM PUBLIC;
CREATE TRIGGER acompanha_o_documento AFTER INSERT ON andamento_da_compra FOR EACH ROW EXECUTE FUNCTION acompanha_o_documento();

-- A parte que já foi enviada ou aprovada não perde o nome quando a conta é apagada: a página e o PDF dizem a mesma coisa.
CREATE FUNCTION parte_ja_assinada(documento INTEGER, parte INTEGER) RETURNS BOOLEAN LANGUAGE sql STABLE SECURITY DEFINER SET search_path FROM CURRENT COST 1000 AS $c$
  SELECT EXISTS (SELECT 1 FROM documento_aprovado d WHERE d.documento_id = documento AND parte <= d.ate_a_parte)
$c$;
REVOKE EXECUTE ON FUNCTION parte_ja_assinada(INTEGER, INTEGER) FROM PUBLIC;

-- As três funções abaixo são as da migração 0060, com uma mudança cada uma: a limpeza e a lista de trechos pulam a parte já assinada, e a saída do teste apaga antes o que foi aprovado.
CREATE OR REPLACE FUNCTION tirar_dos_textos(prefeitura INTEGER, padroes TEXT[], no_lugar TEXT, exato BOOLEAN DEFAULT FALSE) RETURNS JSONB
  LANGUAGE plpgsql SECURITY DEFINER SET search_path FROM CURRENT AS $c$
DECLARE
  c RECORD;
  padrao TEXT;
  inicio TEXT;
  por TEXT;
  por_escrito TEXT;
  n INTEGER;
  mudados JSONB := '{}'::jsonb;
BEGIN
  FOR c IN SELECT * FROM colunas_com_texto_da_compra() LOOP
    inicio := CASE WHEN exato THEN '(?c)' ELSE '' END || comeco_da_palavra(c.no_json);
    FOREACH padrao IN ARRAY padroes LOOP
      CONTINUE WHEN padrao IS NULL OR padrao = '';
      FOREACH por IN ARRAY ARRAY[no_lugar, '[nome retirado]'] LOOP      -- o segundo só quando o primeiro não cabe no tamanho da coluna
        por_escrito := por;
        IF c.no_json THEN
          por_escrito := to_json(por)::text;
          por_escrito := substr(por_escrito, 2, length(por_escrito) - 2);
        END IF;
        BEGIN
          EXECUTE format('UPDATE %s SET %I = regexp_replace(%I::text, $1, $2, ''gi'')%s WHERE %I::text ~* $1 AND %I IN '
                         '(SELECT p.id FROM processo p JOIN secretaria s ON s.id = p.secretaria_id WHERE s.prefeitura_id = $3)%s',
                         c.tabela, c.coluna, c.coluna, CASE WHEN c.no_json THEN '::jsonb' ELSE '' END, c.coluna, c.liga,
                         CASE WHEN c.tabela = 'parte_do_documento'::regclass THEN ' AND NOT parte_ja_assinada(documento_id, id)' ELSE '' END)
            USING inicio || '(?:' || padrao || ')(?![A-Za-z0-9À-ÖØ-öø-ÿ])', replace(por_escrito, '\', '\\'), prefeitura;
          GET DIAGNOSTICS n = ROW_COUNT;
          IF n > 0 THEN
            mudados := mudados || jsonb_build_object(c.tabela::text || '.' || c.coluna, COALESCE((mudados ->> (c.tabela::text || '.' || c.coluna))::integer, 0) + n);
          END IF;
          EXIT;
        EXCEPTION WHEN check_violation THEN
          IF por = '[nome retirado]' THEN
            RAISE;
          END IF;
        END;
      END LOOP;
    END LOOP;
  END LOOP;
  RETURN mudados;
END
$c$;

CREATE OR REPLACE FUNCTION trechos_do_nome(prefeitura INTEGER, quem TEXT, padrao TEXT, exato BOOLEAN, inteiro BOOLEAN) RETURNS TABLE (compra INTEGER, trecho TEXT)
  LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $c$
DECLARE
  c RECORD;
BEGIN
  FOR c IN SELECT * FROM colunas_com_texto_da_compra() LOOP
    RETURN QUERY EXECUTE format('SELECT p.id::integer, btrim(regexp_replace(m[1], ''\s+|\\[nrt]|["{}\[\]]+'', '' '', ''g'')) FROM %s t JOIN processo p ON p.id = t.%I '
                                'JOIN secretaria s ON s.id = p.secretaria_id CROSS JOIN LATERAL regexp_matches(t.%I::text, $2, ''gi'') m '
                                'WHERE s.prefeitura_id = $3 AND ($4 OR btrim(t.%I::text) <> $1)%s', c.tabela, c.liga, c.coluna, c.coluna,
                                CASE WHEN c.tabela = 'parte_do_documento'::regclass THEN ' AND NOT parte_ja_assinada(t.documento_id, t.id)' ELSE '' END)
      USING quem, CASE WHEN exato THEN '(?c)' ELSE '' END || '(.{0,50}' || comeco_da_palavra(c.no_json) || '(?:' || padrao || ')(?![A-Za-z0-9À-ÖØ-öø-ÿ]).{0,50})', prefeitura, inteiro;
  END LOOP;
END
$c$;

CREATE OR REPLACE FUNCTION apagar_dados_do_teste(prefeitura INTEGER, quem INTEGER, agora TEXT, conferidos TEXT[] DEFAULT '{}') RETURNS JSONB
  LANGUAGE plpgsql SECURITY DEFINER SET search_path FROM CURRENT AS $c$
DECLARE
  f fim_do_teste;
  x RECORD;
  contas INTEGER := 0;
  nomes INTEGER;
  tirados INTEGER := 0;
  saiu JSONB;
BEGIN
  SELECT * INTO f FROM fim_do_teste WHERE prefeitura_id = prefeitura FOR UPDATE;
  -- os 30 dias contam do fim do teste, e os 7, do dia em que o aviso saiu de verdade: o fim gravado com atraso, ou a rotina do dia parada, não encurta o aviso
  IF NOT FOUND OR f.contratou_em IS NOT NULL OR f.apagado_em IS NOT NULL OR f.avisado_em IS NULL
     OR NOT EXISTS (SELECT 1 FROM usuario u WHERE u.id = quem AND u.prefeitura_id = prefeitura AND u.ve_custo AND u.apagada_em IS NULL AND u.acesso_bloqueado_em IS NULL)
     OR (now() AT TIME ZONE 'America/Sao_Paulo')::date < f.terminou_em + 30
     OR (now() AT TIME ZONE 'America/Sao_Paulo')::date < (f.avisado_em AT TIME ZONE 'America/Sao_Paulo')::date + 7 THEN
    RAISE EXCEPTION 'os dados do teste nao podem sair: falta o fim do teste, o aviso, a confirmacao ou o prazo, ou ha contrato assinado, ou eles ja sairam';
  END IF;
  -- o que foi aprovado no teste sai com os nomes e os arquivos (migração 0073), e com isso os textos dele deixam de estar protegidos e são limpos como os outros
  DELETE FROM documento_aprovado d USING andamento_da_compra a, processo p, secretaria s
    WHERE a.id = d.envio_id AND p.id = a.processo_id AND s.id = p.secretaria_id AND s.prefeitura_id = prefeitura;
  -- antes das contas, porque depois delas ninguém sabe mais quais eram os nomes. O de quem já tinha saído espera as contas, porque ele pode estar dentro do nome de uma delas
  FOR x IN SELECT DISTINCT n.nome FROM nomes_a_conferir(prefeitura) n WHERE n.nome = ANY (conferidos)
             AND NOT EXISTS (SELECT 1 FROM usuario u WHERE u.prefeitura_id = prefeitura AND u.nome_que_ficou = n.nome) LOOP
    PERFORM tirar_dos_textos(prefeitura, ARRAY[padrao_a_conferir(x.nome)], '[nome retirado]', TRUE);
    tirados := tirados + 1;
  END LOOP;
  -- o nome mais comprido sai primeiro, porque o menor pode estar dentro dele
  FOR x IN SELECT id FROM usuario WHERE prefeitura_id = prefeitura AND NOT ve_custo AND apagada_em IS NULL ORDER BY length(btrim(nome)) DESC, id LOOP
    PERFORM apagar_conta(x.id, agora);
    contas := contas + 1;
  END LOOP;
  FOR x IN SELECT DISTINCT u.nome_que_ficou AS nome, length(u.nome_que_ficou) AS tamanho FROM usuario u WHERE u.prefeitura_id = prefeitura AND u.nome_que_ficou = ANY (conferidos) ORDER BY 2 DESC, 1 LOOP
    PERFORM tirar_dos_textos(prefeitura, ARRAY[padrao_do_que_ficou(prefeitura, x.nome)], '[nome retirado]', padrao_do_nome(x.nome) IS NULL);
    tirados := tirados + 1;
  END LOOP;
  UPDATE usuario SET nome_que_ficou = NULL WHERE prefeitura_id = prefeitura AND nome_que_ficou IS NOT NULL;      -- todos já foram vistos na lista
  -- o digitado que é igual ao da conta da Bring só sai dos textos se foi marcado na lista
  FOR x IN SELECT DISTINCT btrim(v.valor) AS nome, length(btrim(v.valor)) AS tamanho FROM nome_digitado_na_compra v WHERE v.prefeitura_id = prefeitura
             AND NOT EXISTS (SELECT 1 FROM usuario u WHERE u.prefeitura_id = prefeitura AND u.apagada_em IS NULL AND nome_aparece_em(v.valor, u.nome)) ORDER BY 2 DESC, 1 LOOP
    PERFORM tirar_dos_textos(prefeitura, ARRAY[padrao_do_nome(x.nome)], '[nome retirado]');
  END LOOP;
  SELECT count(*) INTO nomes FROM nome_digitado_na_compra WHERE prefeitura_id = prefeitura;
  UPDATE campo_da_compra c SET valor = '[nome retirado]' FROM nome_digitado_na_compra v WHERE v.id = c.id AND v.prefeitura_id = prefeitura;
  saiu := jsonb_build_object('contas', contas, 'nomes_digitados', nomes, 'nomes_conferidos', tirados);
  UPDATE fim_do_teste SET confirmado_por = quem, confirmado_em = now(), apagado_em = now(), apagou = saiu WHERE prefeitura_id = prefeitura;
  RETURN saiu;
END
$c$;

-- O que já existe: cada envio, aprovação e devolução passa de novo pela mesma regra, na ordem em que aconteceu.
SELECT acompanhar_o_documento(a) FROM andamento_da_compra a ORDER BY a.id;
