-- Migração 0060 do banco do piloto de compras (27/12/2026): o registro de acesso, a conta apagada e a saída dos dados do teste.
-- NÚMERO: a 0058 é a da pesquisa de preços e a 0059 é a da vez do redator. Esta só sobe com elas ou depois delas.
-- Para que serve: quem administra os acessos da prefeitura vê quem entrou, quando, de que endereço e o que fez. A conta de quem saiu é apagada sem quebrar o histórico
-- das compras. E os dados do teste saem do banco quando o teste acaba sem contrato.
-- Quem grava e lê: contato/registro_de_acesso.py, contato/acesso_do_piloto.py e contato/dados_do_teste.py. Nada aqui apaga compra publicada, que é dado público.

-- 1. O REGISTRO DE ACESSO, uma linha por pedido de quem está dentro do sistema, e uma por tentativa de entrar.
-- As três referências ficam SEM a ligação do banco (REFERENCES) de propósito: a linha vale 6 meses, também depois de a conta ou a compra sair, e uma ligação
-- impediria a saída delas. Senha e texto digitado não entram: página e detalhe só aceitam nome fixo, em letra minúscula, número e hífen, e é o banco que recusa.
CREATE TABLE registro_de_acesso (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  pedido UUID NOT NULL UNIQUE,                                      -- um por pedido: a nuvem repete a gravação que falhou, e a linha não entra duas vezes
  quando TIMESTAMPTZ NOT NULL,
  prefeitura_id INTEGER,                                            -- vazia só quando ninguém sabe de que prefeitura é a tentativa de entrar
  secretaria_id INTEGER,                                            -- a de quem pediu, naquela hora
  usuario_id INTEGER,
  endereco INET,                                                    -- vazio quando o site não disse de onde veio o pedido
  o_que TEXT NOT NULL CHECK (o_que IN ('entrou', 'nao-entrou', 'saiu', 'abriu', 'baixou', 'mudou', 'enviou', 'aprovou', 'devolveu', 'recusado', 'falhou')),
  pagina TEXT NOT NULL CHECK (pagina ~ '^[a-z][a-z0-9-]{0,59}$'),
  processo_id INTEGER,
  detalhe TEXT CHECK (detalhe ~ '^[a-z0-9][a-z0-9-]{0,59}$'),
  resposta SMALLINT NOT NULL CHECK (resposta BETWEEN 100 AND 599)
);
CREATE INDEX registro_de_acesso_da_prefeitura ON registro_de_acesso (prefeitura_id, quando DESC, id DESC);
CREATE INDEX registro_de_acesso_por_idade ON registro_de_acesso (quando);

-- A mesma regra de quem cuida dos usuários (migração 0054): o setor de compras vê a prefeitura inteira, e quem cria os acessos de uma secretaria vê só a dela.
-- O usuário comum não vê linha nenhuma, nem a própria.
ALTER TABLE registro_de_acesso ENABLE ROW LEVEL SECURITY;
CREATE POLICY fora_do_papel_de_acesso_grava_e_le_o_registro ON registro_de_acesso
  USING (current_user <> 'compras_acesso') WITH CHECK (current_user <> 'compras_acesso');
CREATE POLICY ve_o_registro_de_quem_cuida ON registro_de_acesso FOR SELECT TO compras_acesso
  USING (prefeitura_id = compras_variavel('app.prefeitura_id')::integer
         AND (compras_variavel('app.papel') = 'central'
              OR (compras_variavel('app.cria_acessos') = 'sim' AND secretaria_id = compras_variavel('app.secretaria_id')::integer)));
GRANT SELECT ON registro_de_acesso TO compras_acesso;

-- Só o dono apaga, e só o que passou de 6 meses (o prazo do artigo 15 do Marco Civil da Internet). A rotina do dia chama.
CREATE FUNCTION limpar_registro_de_acesso() RETURNS INTEGER
  LANGUAGE plpgsql SECURITY DEFINER SET search_path FROM CURRENT AS $c$
DECLARE
  n INTEGER;
BEGIN
  DELETE FROM registro_de_acesso WHERE quando < now() - INTERVAL '6 months';
  GET DIAGNOSTICS n = ROW_COUNT;
  RETURN n;
END
$c$;
REVOKE EXECUTE ON FUNCTION limpar_registro_de_acesso() FROM PUBLIC;

-- 2. A CONTA APAGADA. A linha fica, porque o histórico das compras aponta para ela, e tudo o que diz quem é a pessoa sai.
ALTER TABLE usuario ADD COLUMN apagada_em TEXT;
GRANT SELECT (apagada_em) ON usuario TO compras_acesso;

-- No lugar do nome ficam o cargo e a secretaria. O e-mail fica livre para outra conta. A coluna que não está na lista das que ficam é esvaziada pelo próprio catálogo
-- do banco, e por isso cargo, matrícula e portaria, que chegam em outra migração, já nascem cobertos. O nome, o e-mail e a matrícula saem também dos textos das
-- compras da prefeitura (as tabelas que apontam para a compra, achadas pelo catálogo).
-- O nome de uma palavra só não é procurado nos textos, porque ele estragaria outras palavras. O nome igual ao de outra conta viva também não, porque ninguém sabe
-- de qual das duas o texto fala. Nos dois casos a resposta diz "nos_textos": false, e a tela avisa.
CREATE FUNCTION apagar_conta(conta INTEGER, agora TEXT) RETURNS JSONB
  LANGUAGE plpgsql SECURITY DEFINER SET search_path FROM CURRENT AS $c$
DECLARE
  antes JSONB;
  no_lugar TEXT;
  nome_dela TEXT;
  mudancas TEXT := '';
  padroes TEXT[] := '{}';
  letra TEXT;
  nome_procurado TEXT;
  padrao TEXT;
  inicio TEXT;
  de_dentro TEXT;
  por TEXT;
  por_no_json TEXT;
  so_da_prefeitura TEXT;
  c RECORD;
  n INTEGER;
  mudados JSONB := '{}'::jsonb;
BEGIN
  SELECT to_jsonb(u) || jsonb_build_object('nome_da_secretaria', s.nome) INTO antes
    FROM usuario u LEFT JOIN secretaria s ON s.id = u.secretaria_id WHERE u.id = conta FOR UPDATE OF u;
  IF antes IS NULL OR antes ->> 'apagada_em' IS NOT NULL THEN
    RETURN jsonb_build_object('apagou', false);
  END IF;
  no_lugar := left(COALESCE(NULLIF(btrim(antes ->> 'cargo'), ''), 'Servidor') || ', ' || COALESCE(antes ->> 'nome_da_secretaria', 'setor de compras'), 120);
  nome_dela := btrim(antes ->> 'nome');

  -- o que se procura nos textos: o e-mail, a matrícula escrita depois da palavra matrícula, e o nome, com ou sem acento e em qualquer caixa
  padroes := padroes || regexp_replace(antes ->> 'email', '([^[:alnum:]])', '\\\1', 'g');
  IF btrim(COALESCE(antes ->> 'matricula', '')) <> '' THEN
    padroes := padroes || ('(?<=matr[ií]cula[^[:alnum:]]{0,12}(n[^[:alnum:]]{0,4})?)' || regexp_replace(btrim(antes ->> 'matricula'), '([^[:alnum:]])', '\\\1', 'g'));
  END IF;
  IF nome_dela ~ '\s' AND NOT EXISTS (SELECT 1 FROM usuario o WHERE o.id <> conta AND o.apagada_em IS NULL AND lower(btrim(o.nome)) = lower(nome_dela)) THEN
    nome_procurado := regexp_replace(nome_dela, '([^[:alnum:][:space:]])', '\\\1', 'g');
    FOREACH letra IN ARRAY ARRAY['aáàâãäAÁÀÂÃÄ', 'eéèêëEÉÈÊË', 'iíìîïIÍÌÎÏ', 'oóòôõöOÓÒÔÕÖ', 'uúùûüUÚÙÛÜ', 'cçCÇ', 'nñNÑ'] LOOP
      nome_procurado := regexp_replace(nome_procurado, '[' || letra || ']', '[' || letra || ']', 'g');
    END LOOP;
    padroes := padroes || regexp_replace(nome_procurado, '\s+', '([[:space:]]|\\\\[nrt])+', 'g');
  END IF;

  so_da_prefeitura := ' IN (SELECT p.id FROM processo p JOIN secretaria s ON s.id = p.secretaria_id WHERE s.prefeitura_id = ' || (antes ->> 'prefeitura_id') || ')';
  FOR c IN SELECT a.attrelid::regclass AS tabela, a.attname AS coluna, a.atttypid = 'jsonb'::regtype AS no_json, l.liga
           FROM (SELECT 'processo'::regclass::oid AS conrelid, 'id'::name AS liga
                 UNION SELECT f.conrelid, k.attname FROM pg_constraint f JOIN pg_attribute k ON k.attrelid = f.conrelid AND k.attnum = f.conkey[1]
                       WHERE f.contype = 'f' AND f.confrelid = 'processo'::regclass AND f.confkey[1] = (SELECT attnum FROM pg_attribute WHERE attrelid = f.confrelid AND attname = 'id')) l
           JOIN pg_attribute a ON a.attrelid = l.conrelid AND a.attnum > 0 AND NOT a.attisdropped AND a.attgenerated = ''
                              AND a.atttypid IN ('text'::regtype, 'jsonb'::regtype) ORDER BY 1, a.attnum LOOP
    -- no JSON a quebra de linha vem escrita como barra e letra, e ela não faz parte da palavra seguinte
    inicio := '(?<![A-Za-z0-9À-ÖØ-öø-ÿ])';
    IF c.no_json THEN
      inicio := '(?:' || inicio || '|(?<=\\[nrtbf]))';
    END IF;
    FOREACH padrao IN ARRAY padroes LOOP
      de_dentro := inicio || '(?:' || padrao || ')(?![A-Za-z0-9À-ÖØ-öø-ÿ])';
      FOREACH por IN ARRAY ARRAY[no_lugar, '[conta apagada]'] LOOP      -- o segundo só quando o primeiro não cabe no tamanho da coluna
        por_no_json := por;
        IF c.no_json THEN
          por_no_json := to_json(por)::text;
          por_no_json := substr(por_no_json, 2, length(por_no_json) - 2);
        END IF;
        BEGIN
          EXECUTE format('UPDATE %s SET %I = regexp_replace(%I::text, $1, $2, ''gi'')%s WHERE %I %s AND %I::text ~* $1',
                         c.tabela, c.coluna, c.coluna, CASE WHEN c.no_json THEN '::jsonb' ELSE '' END, c.liga, so_da_prefeitura, c.coluna)
            USING de_dentro, replace(por_no_json, '\', '\\');
          GET DIAGNOSTICS n = ROW_COUNT;
          IF n > 0 THEN
            mudados := mudados || jsonb_build_object(c.tabela::text || '.' || c.coluna, COALESCE((mudados ->> (c.tabela::text || '.' || c.coluna))::integer, 0) + n);
          END IF;
          EXIT;
        EXCEPTION WHEN check_violation THEN
          IF por = '[conta apagada]' THEN
            RAISE;
          END IF;
        END;
      END LOOP;
    END LOOP;
  END LOOP;

  FOR c IN SELECT a.attname AS coluna, a.attnotnull AS obrigatoria FROM pg_attribute a
           WHERE a.attrelid = 'usuario'::regclass AND a.attnum > 0 AND NOT a.attisdropped AND a.attgenerated = ''
             AND a.attname <> ALL (ARRAY['id', 'prefeitura_id', 'secretaria_id', 'papel', 'nome', 'email', 'senha_hash', 'acesso_bloqueado_em', 'sessoes_valem_desde', 'apagada_em']) LOOP
    mudancas := mudancas || format(', %I = %s', c.coluna, CASE WHEN c.obrigatoria THEN 'DEFAULT' ELSE 'NULL' END);
  END LOOP;
  -- o acesso bloqueado faz toda operação recusar a conta (usuario_por_id), e a senha guardada deixa de ter o formato de senha, e por isso nenhuma confere
  EXECUTE 'UPDATE usuario SET nome = $2, email = ''conta-'' || id || ''@apagada.invalid'', senha_hash = ''conta-apagada'', acesso_bloqueado_em = $3, '
          'sessoes_valem_desde = extract(epoch FROM now())::bigint, apagada_em = $3' || mudancas || ' WHERE id = $1' USING conta, no_lugar, agora;
  UPDATE aprovador_do_documento SET retirado_em = agora WHERE usuario_id = conta AND retirado_em IS NULL;
  RETURN jsonb_build_object('apagou', true, 'no_lugar', no_lugar, 'nos_textos', nome_procurado IS NOT NULL, 'mudados', mudados);
END
$c$;
REVOKE EXECUTE ON FUNCTION apagar_conta(INTEGER, TEXT) FROM PUBLIC;

-- 3. A SAÍDA DOS DADOS DO TESTE. Uma linha por prefeitura, escrita só por quem é da Bring (contato/dados_do_teste.py).
-- terminou_em é o último dia do teste. O aviso sai 23 dias depois, e os dados podem sair a partir do trigésimo, só com a confirmação. Com contrato assinado nada sai.
CREATE TABLE fim_do_teste (
  prefeitura_id INTEGER PRIMARY KEY REFERENCES prefeitura (id),
  terminou_em DATE NOT NULL,
  contratou_em DATE,
  avisado_em TIMESTAMPTZ,                                           -- quando o aviso dos 7 dias saiu, para ele não sair todo dia
  confirmado_por INTEGER,
  confirmado_em TIMESTAMPTZ,
  apagado_em TIMESTAMPTZ,
  apagou JSONB,                                                     -- quantas linhas saíram de cada tabela
  CHECK ((confirmado_por IS NULL) = (confirmado_em IS NULL)),
  CHECK (apagado_em IS NULL OR (confirmado_em IS NOT NULL AND contratou_em IS NULL))
);

-- O que sairia (conta sem apagar) e o que sai. Os dois passam pela mesma lista, a do catálogo do banco, para o aviso nunca prometer uma coisa e a saída fazer outra.
-- Saem as compras da prefeitura, tudo o que aponta para elas e as contas, menos a da Bring. Ficam a compra publicada, que é pública, e o registro de acesso, que a lei
-- manda guardar por 6 meses e que sai sozinho depois disso.
CREATE FUNCTION o_que_sai_do_teste(prefeitura INTEGER) RETURNS JSONB
  LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $c$
DECLARE
  t RECORD;
  n INTEGER;
  soma JSONB := '{}'::jsonb;
BEGIN
  FOR t IN SELECT f.conrelid::regclass AS tabela, a.attname AS processo FROM pg_constraint f JOIN pg_attribute a ON a.attrelid = f.conrelid AND a.attnum = f.conkey[1]
           WHERE f.contype = 'f' AND f.confrelid = 'processo'::regclass ORDER BY 1 LOOP
    EXECUTE format('SELECT count(*) FROM %s x JOIN processo p ON p.id = x.%I JOIN secretaria s ON s.id = p.secretaria_id WHERE s.prefeitura_id = $1', t.tabela, t.processo)
      INTO n USING prefeitura;
    soma := soma || jsonb_build_object(t.tabela::text, n);
  END LOOP;
  SELECT count(*) INTO n FROM processo p JOIN secretaria s ON s.id = p.secretaria_id WHERE s.prefeitura_id = prefeitura;
  soma := soma || jsonb_build_object('processo', n);
  SELECT count(*) INTO n FROM usuario u WHERE u.prefeitura_id = prefeitura AND NOT u.ve_custo;
  RETURN soma || jsonb_build_object('usuario', n);
END
$c$;
REVOKE EXECUTE ON FUNCTION o_que_sai_do_teste(INTEGER) FROM PUBLIC;

-- A própria função confere o contrato, a confirmação e o prazo: nenhum defeito de tela apaga dado de uma prefeitura que contratou, ou antes da hora.
CREATE FUNCTION apagar_dados_do_teste(prefeitura INTEGER, agora TEXT) RETURNS JSONB
  LANGUAGE plpgsql SECURITY DEFINER SET search_path FROM CURRENT AS $c$
DECLARE
  f fim_do_teste;
  t RECORD;
  u RECORD;
  n INTEGER;
  contas INTEGER := 0;
  saem INTEGER[];
  saiu JSONB := '{}'::jsonb;
BEGIN
  SELECT * INTO f FROM fim_do_teste WHERE prefeitura_id = prefeitura FOR UPDATE;
  IF NOT FOUND OR f.contratou_em IS NOT NULL OR f.confirmado_em IS NULL OR f.apagado_em IS NOT NULL
     OR (now() AT TIME ZONE 'America/Sao_Paulo')::date < f.terminou_em + 30 THEN
    RAISE EXCEPTION 'os dados do teste nao podem sair: falta o fim do teste, a confirmacao ou o prazo, ou ha contrato assinado, ou eles ja sairam';
  END IF;
  saem := ARRAY(SELECT p.id FROM processo p JOIN secretaria s ON s.id = p.secretaria_id WHERE s.prefeitura_id = prefeitura);
  -- da tabela mais nova para a mais velha, porque só a mais nova pode apontar para a outra
  FOR t IN SELECT k.conrelid::regclass AS tabela, a.attname AS processo FROM pg_constraint k JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = k.conkey[1]
           WHERE k.contype = 'f' AND k.confrelid = 'processo'::regclass ORDER BY k.conrelid DESC LOOP
    EXECUTE format('DELETE FROM %s WHERE %I = ANY ($1)', t.tabela, t.processo) USING saem;
    GET DIAGNOSTICS n = ROW_COUNT;
    saiu := saiu || jsonb_build_object(t.tabela::text, n);
  END LOOP;
  DELETE FROM processo WHERE id = ANY (saem);
  GET DIAGNOSTICS n = ROW_COUNT;
  saiu := saiu || jsonb_build_object('processo', n);
  -- a conta que nada mais aponta sai inteira. A que ainda tem ligação com alguma tabela fica sem nome, sem e-mail e sem senha
  FOR u IN SELECT id FROM usuario WHERE prefeitura_id = prefeitura AND NOT ve_custo ORDER BY id LOOP
    BEGIN
      DELETE FROM usuario WHERE id = u.id;
    EXCEPTION WHEN foreign_key_violation THEN
      PERFORM apagar_conta(u.id, agora);
    END;
    contas := contas + 1;
  END LOOP;
  saiu := saiu || jsonb_build_object('usuario', contas);
  UPDATE fim_do_teste SET apagado_em = now(), apagou = saiu WHERE prefeitura_id = prefeitura;
  RETURN saiu;
END
$c$;
REVOKE EXECUTE ON FUNCTION apagar_dados_do_teste(INTEGER, TEXT) FROM PUBLIC;
