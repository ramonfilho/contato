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
-- homonimo_saiu: uma conta com este mesmo nome já foi apagada, e o nome dela ficou nos textos, porque ninguém sabia de qual das duas o texto falava.
ALTER TABLE usuario ADD COLUMN apagada_em TEXT, ADD COLUMN homonimo_saiu BOOLEAN NOT NULL DEFAULT FALSE;
GRANT SELECT (apagada_em, ve_custo) ON usuario TO compras_acesso;

-- A senha de outra pessoa do setor de compras (27/12/2026). A regra da migração 0054 só deixa mudar usuário de secretaria, e quem esquecia a senha do perfil "Central de
-- compras" ficava sem saída. A própria conta fica de fora, porque a pessoa troca a dela dizendo a atual, e a da Bring também, porque quem a tomasse veria o custo de IA.
-- A linha só entra do jeito que a troca da senha a deixa. Bloquear a pessoa, com a data do bloqueio, com a espera dos erros ou com a hora das sessões no futuro, o banco recusa.
CREATE POLICY o_central_troca_a_senha_de_outro_central ON usuario FOR UPDATE TO compras_acesso
  USING (prefeitura_id = compras_variavel('app.prefeitura_id')::integer AND compras_variavel('app.papel') = 'central' AND papel = 'central' AND NOT ve_custo
         AND apagada_em IS NULL AND acesso_bloqueado_em IS NULL AND id <> compras_variavel('app.usuario_id')::integer)
  WITH CHECK (prefeitura_id = compras_variavel('app.prefeitura_id')::integer AND papel = 'central' AND NOT ve_custo AND id <> compras_variavel('app.usuario_id')::integer
              AND acesso_bloqueado_em IS NULL AND NOT cria_acessos AND erros_seguidos = 0 AND bloqueado_ate IS NULL AND sessoes_valem_desde <= extract(epoch FROM now()) + 60);

-- O nome como expressão de busca: em qualquer caixa, com ou sem acento, e com qualquer espaço entre as palavras. O nome de uma palavra só volta vazio, porque
-- procurar por ele estragaria outras palavras dos documentos.
CREATE FUNCTION padrao_do_nome(nome TEXT) RETURNS TEXT
  LANGUAGE plpgsql IMMUTABLE AS $c$
DECLARE
  padrao TEXT := regexp_replace(btrim(nome), '([^[:alnum:][:space:]])', '\\\1', 'g');
  letra TEXT;
BEGIN
  IF btrim(nome) !~ '\s' THEN
    RETURN NULL;
  END IF;
  FOREACH letra IN ARRAY ARRAY['aáàâãäAÁÀÂÃÄ', 'eéèêëEÉÈÊË', 'iíìîïIÍÌÎÏ', 'oóòôõöOÓÒÔÕÖ', 'uúùûüUÚÙÛÜ', 'cçCÇ', 'nñNÑ'] LOOP
    padrao := regexp_replace(padrao, '[' || letra || ']', '[' || letra || ']', 'g');
  END LOOP;
  RETURN regexp_replace(padrao, '\s+', '([[:space:]]|\\\\[nrt])+', 'g');
END
$c$;

-- Toda coluna de texto e de JSON da compra e das tabelas que apontam para ela, achadas pelo catálogo do banco. `liga` é a coluna com o número da compra.
CREATE FUNCTION colunas_com_texto_da_compra() RETURNS TABLE (tabela REGCLASS, coluna NAME, no_json BOOLEAN, liga NAME)
  LANGUAGE sql STABLE SET search_path FROM CURRENT AS $c$
  SELECT a.attrelid::regclass, a.attname, a.atttypid = 'jsonb'::regtype, l.liga
  FROM (SELECT 'processo'::regclass::oid AS conrelid, 'id'::name AS liga
        UNION SELECT f.conrelid, k.attname FROM pg_constraint f JOIN pg_attribute k ON k.attrelid = f.conrelid AND k.attnum = f.conkey[1]
              WHERE f.contype = 'f' AND f.confrelid = 'processo'::regclass) l
  JOIN pg_attribute a ON a.attrelid = l.conrelid AND a.attnum > 0 AND NOT a.attisdropped AND a.attgenerated = ''
                     AND a.atttypid IN ('text'::regtype, 'jsonb'::regtype) ORDER BY 1, a.attnum
$c$;

-- O começo de uma palavra. No JSON a quebra de linha vem escrita como barra e letra, e ela não faz parte da palavra seguinte.
CREATE FUNCTION comeco_da_palavra(no_json BOOLEAN) RETURNS TEXT LANGUAGE sql IMMUTABLE AS $c$
  SELECT CASE WHEN no_json THEN '(?:(?<![A-Za-z0-9À-ÖØ-öø-ÿ])|(?<=\\[nrtbf]))' ELSE '(?<![A-Za-z0-9À-ÖØ-öø-ÿ])' END
$c$;

-- Se o nome, do jeito que ele é procurado nos textos, aparece no outro: os dois são iguais, ou um está inteiro dentro do outro (Maria Silva em Maria Silva Santos).
CREATE FUNCTION nome_aparece_em(nome TEXT, outro TEXT) RETURNS BOOLEAN LANGUAGE sql IMMUTABLE AS $c$
  SELECT COALESCE(outro ~* (comeco_da_palavra(FALSE) || '(?:' || padrao_do_nome(nome) || ')(?![A-Za-z0-9À-ÖØ-öø-ÿ])'), FALSE)
$c$;

-- Troca cada padrão pelo texto dado em todas essas colunas, só nas compras daquela prefeitura. Devolve quantas linhas mudaram em cada coluna. Com `exato`, a letra
-- maiúscula conta: "Rosa" sai, e o papel rosa fica.
CREATE FUNCTION tirar_dos_textos(prefeitura INTEGER, padroes TEXT[], no_lugar TEXT, exato BOOLEAN DEFAULT FALSE) RETURNS JSONB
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
                         '(SELECT p.id FROM processo p JOIN secretaria s ON s.id = p.secretaria_id WHERE s.prefeitura_id = $3)',
                         c.tabela, c.coluna, c.coluna, CASE WHEN c.no_json THEN '::jsonb' ELSE '' END, c.coluna, c.liga)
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
REVOKE EXECUTE ON FUNCTION tirar_dos_textos(INTEGER, TEXT[], TEXT, BOOLEAN) FROM PUBLIC;

-- No lugar do nome ficam o cargo e a secretaria. O e-mail fica livre para outra conta. A coluna que não está na lista das que ficam é esvaziada pelo próprio catálogo
-- do banco, e por isso cargo, matrícula e portaria, que chegam em outra migração, já nascem cobertos. O nome, o e-mail e a matrícula saem também dos textos das compras.
-- O nome que aparece no de outra conta viva da mesma prefeitura fica nos textos, porque ninguém sabe de qual das duas o texto fala, e o de uma palavra só também. Nos dois
-- casos a resposta diz "nos_textos": false, e a tela avisa. Quando a última conta com aquele nome sai, ele sai dos textos sem cargo no lugar: o texto pode ser da outra pessoa.
CREATE FUNCTION apagar_conta(conta INTEGER, agora TEXT) RETURNS JSONB
  LANGUAGE plpgsql SECURITY DEFINER SET search_path FROM CURRENT AS $c$
DECLARE
  antes JSONB;
  no_lugar TEXT;
  do_nome TEXT;
  da_matricula TEXT;
  mudancas TEXT := '';
  c RECORD;
  mudados JSONB;
BEGIN
  SELECT to_jsonb(u) || jsonb_build_object('nome_da_secretaria', s.nome) INTO antes
    FROM usuario u LEFT JOIN secretaria s ON s.id = u.secretaria_id WHERE u.id = conta FOR UPDATE OF u;
  IF antes IS NULL OR antes ->> 'apagada_em' IS NOT NULL THEN
    RETURN jsonb_build_object('apagou', false);
  END IF;
  no_lugar := left(COALESCE(NULLIF(btrim(antes ->> 'cargo'), ''), 'Servidor') || ', ' || COALESCE(antes ->> 'nome_da_secretaria', 'setor de compras'), 120);
  UPDATE usuario o SET homonimo_saiu = o.homonimo_saiu OR nome_aparece_em(o.nome, antes ->> 'nome')
    WHERE o.id <> conta AND o.prefeitura_id = (antes ->> 'prefeitura_id')::integer AND o.apagada_em IS NULL AND nome_aparece_em(antes ->> 'nome', o.nome);
  IF NOT FOUND THEN
    do_nome := padrao_do_nome(antes ->> 'nome');
  END IF;
  IF btrim(COALESCE(antes ->> 'matricula', '')) <> '' THEN      -- só o número escrito depois da palavra matrícula: sozinho ele pode ser o código de um item
    da_matricula := '(?<=matr[ií]cula[^[:alnum:]]{0,12}(n[^0-9]{0,4})?)' || regexp_replace(btrim(antes ->> 'matricula'), '([^[:alnum:]])', '\\\1', 'g');
  END IF;
  mudados := tirar_dos_textos((antes ->> 'prefeitura_id')::integer, ARRAY[regexp_replace(antes ->> 'email', '([^[:alnum:]])', '\\\1', 'g'),
                                                                                CASE WHEN NOT (antes ->> 'homonimo_saiu')::boolean THEN do_nome END], no_lugar)
             || tirar_dos_textos((antes ->> 'prefeitura_id')::integer, ARRAY[CASE WHEN (antes ->> 'homonimo_saiu')::boolean THEN do_nome END], '[nome retirado]')
             || tirar_dos_textos((antes ->> 'prefeitura_id')::integer, ARRAY[da_matricula], '[retirada]');

  FOR c IN SELECT a.attname AS coluna, a.attnotnull AS obrigatoria FROM pg_attribute a
           WHERE a.attrelid = 'usuario'::regclass AND a.attnum > 0 AND NOT a.attisdropped AND a.attgenerated = ''
             AND a.attname <> ALL (ARRAY['id', 'prefeitura_id', 'secretaria_id', 'papel', 'nome', 'email', 'senha_hash', 'acesso_bloqueado_em', 'sessoes_valem_desde', 'apagada_em']) LOOP
    mudancas := mudancas || format(', %I = %s', c.coluna, CASE WHEN c.obrigatoria THEN 'DEFAULT' ELSE 'NULL' END);
  END LOOP;
  -- o acesso bloqueado faz toda operação recusar a conta (usuario_por_id), e a senha guardada deixa de ter o formato de senha, e por isso nenhuma confere
  EXECUTE 'UPDATE usuario SET nome = $2, email = ''conta-'' || id || ''@apagada.invalid'', senha_hash = ''conta-apagada'', acesso_bloqueado_em = $3, '
          'sessoes_valem_desde = extract(epoch FROM now())::bigint, apagada_em = $3' || mudancas || ' WHERE id = $1' USING conta, no_lugar, agora;
  UPDATE aprovador_do_documento SET retirado_em = agora WHERE usuario_id = conta AND retirado_em IS NULL;
  RETURN jsonb_build_object('apagou', true, 'no_lugar', no_lugar, 'nos_textos', do_nome IS NOT NULL, 'mudados', mudados);
END
$c$;
REVOKE EXECUTE ON FUNCTION apagar_conta(INTEGER, TEXT) FROM PUBLIC;

-- 3. A SAÍDA DOS DADOS DO TESTE (Decisão 302, 27/12/2026, entrada 1326 do registro). Uma linha por prefeitura, escrita só por quem é da Bring (contato/dados_do_teste.py).
-- terminou_em é o último dia do teste. O aviso sai 23 dias depois, e as contas e os nomes podem sair a partir do trigésimo, só com a confirmação. Sem o aviso, ou com menos
-- de 7 dias dele, nada sai. Com contrato também não.
CREATE TABLE fim_do_teste (
  prefeitura_id INTEGER PRIMARY KEY REFERENCES prefeitura (id),
  terminou_em DATE NOT NULL,
  contratou_em DATE,
  avisado_em TIMESTAMPTZ,                                           -- quando o aviso dos 7 dias saiu, para ele não sair todo dia
  confirmado_por INTEGER,
  confirmado_em TIMESTAMPTZ,
  apagado_em TIMESTAMPTZ,
  apagou JSONB,                                                     -- quantas contas e quantos nomes digitados saíram
  CHECK ((confirmado_por IS NULL) = (confirmado_em IS NULL)),
  CHECK (apagado_em IS NULL OR (confirmado_em IS NOT NULL AND contratou_em IS NULL AND avisado_em IS NOT NULL))
);

-- O campo da compra que leva nome de pessoa, pelo nome do campo. O campo novo com estas palavras (gestor, fiscal) já entra.
-- O cargo e a secretaria que ficaram no lugar de uma conta apagada não são nome de ninguém, nem o nome de uma secretaria.
CREATE VIEW nome_digitado_na_compra AS
  SELECT c.id, c.valor, s.prefeitura_id FROM campo_da_compra c JOIN processo p ON p.id = c.processo_id JOIN secretaria s ON s.id = p.secretaria_id
  WHERE c.campo ~ '(responsavel|gestor|fiscal|servidor|agente|pregoeiro|autoridade|nome)' AND c.valor IS NOT NULL
    AND NOT EXISTS (SELECT 1 FROM usuario u WHERE u.apagada_em IS NOT NULL AND u.nome = c.valor)
    AND NOT EXISTS (SELECT 1 FROM secretaria x WHERE lower(x.nome) = lower(btrim(c.valor)));

-- O nome como ele foi escrito, com a primeira letra maiúscula e todo em maiúsculas. Serve para o nome que alguém precisa conferir.
CREATE FUNCTION padrao_a_conferir(nome TEXT) RETURNS TEXT LANGUAGE sql IMMUTABLE AS $c$
  SELECT string_agg(DISTINCT regexp_replace(v, '([^[:alnum:][:space:]])', '\\\1', 'g'), '|') FROM unnest(ARRAY[btrim(nome), initcap(btrim(nome)), upper(btrim(nome))]) v
$c$;

-- Os nomes que a saída não tira sozinha dos textos, com cada trecho em que aparecem: o de uma palavra só (Rosa também é cor) e o igual ao da conta da Bring, que fica.
-- Quem confirma a saída vê a lista e desmarca o que não é nome de pessoa. O campo que é só o nome não entra, porque ele sai de qualquer jeito.
CREATE FUNCTION nomes_a_conferir(prefeitura INTEGER) RETURNS TABLE (nome TEXT, compra INTEGER, trecho TEXT)
  LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $c$
DECLARE
  x RECORD;
  c RECORD;
BEGIN
  FOR x IN SELECT DISTINCT btrim(d.quem) AS quem
           FROM (SELECT u.nome AS quem FROM usuario u WHERE u.prefeitura_id = prefeitura AND NOT u.ve_custo AND u.apagada_em IS NULL
                 UNION SELECT v.valor FROM nome_digitado_na_compra v WHERE v.prefeitura_id = prefeitura) d
           WHERE length(btrim(d.quem)) > 1 AND btrim(d.quem) <> '[nome retirado]'
             AND (padrao_do_nome(d.quem) IS NULL OR EXISTS (SELECT 1 FROM usuario f WHERE f.prefeitura_id = prefeitura AND f.ve_custo AND f.apagada_em IS NULL AND nome_aparece_em(d.quem, f.nome)))
           ORDER BY 1 LOOP
    FOR c IN SELECT * FROM colunas_com_texto_da_compra() LOOP
      RETURN QUERY EXECUTE format('SELECT $1, p.id::integer, btrim(regexp_replace(m[1], ''\s+|\\[nrt]|["{}\[\]]+'', '' '', ''g'')) FROM %s t JOIN processo p ON p.id = t.%I '
                                  'JOIN secretaria s ON s.id = p.secretaria_id CROSS JOIN LATERAL regexp_matches(t.%I::text, $2, ''g'') m '
                                  'WHERE s.prefeitura_id = $3 AND btrim(t.%I::text) <> $1', c.tabela, c.liga, c.coluna, c.coluna)
        USING x.quem, '(?c)(.{0,50}' || comeco_da_palavra(c.no_json) || '(?:' || padrao_a_conferir(x.quem) || ')(?![A-Za-z0-9À-ÖØ-öø-ÿ]).{0,50})', prefeitura;
    END LOOP;
  END LOOP;
END
$c$;
REVOKE EXECUTE ON FUNCTION nomes_a_conferir(INTEGER) FROM PUBLIC;

-- Saem as contas da prefeitura, menos a da Bring, e o nome de pessoa digitado numa compra (responsável, gestor, fiscal), que pode nem ter conta. As compras e os
-- documentos ficam, sem nome. A própria função confere o contrato, a confirmação e o prazo: nenhum defeito de tela tira dado de quem contratou, ou antes da hora.
-- `conferidos` são os nomes da lista acima que a pessoa deixou marcados. O nome que não está na lista é ignorado.
CREATE FUNCTION apagar_dados_do_teste(prefeitura INTEGER, agora TEXT, conferidos TEXT[] DEFAULT '{}') RETURNS JSONB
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
  IF NOT FOUND OR f.contratou_em IS NOT NULL OR f.confirmado_em IS NULL OR f.apagado_em IS NOT NULL OR f.avisado_em IS NULL
     OR (now() AT TIME ZONE 'America/Sao_Paulo')::date < f.terminou_em + 30
     OR (now() AT TIME ZONE 'America/Sao_Paulo')::date < (f.avisado_em AT TIME ZONE 'America/Sao_Paulo')::date + 7 THEN
    RAISE EXCEPTION 'os dados do teste nao podem sair: falta o fim do teste, o aviso, a confirmacao ou o prazo, ou ha contrato assinado, ou eles ja sairam';
  END IF;
  -- antes das contas, porque depois delas ninguém sabe mais quais eram os nomes
  FOR x IN SELECT DISTINCT n.nome FROM nomes_a_conferir(prefeitura) n WHERE n.nome = ANY (conferidos) LOOP
    PERFORM tirar_dos_textos(prefeitura, ARRAY[padrao_a_conferir(x.nome)], '[nome retirado]', TRUE);
    tirados := tirados + 1;
  END LOOP;
  -- o nome mais comprido sai primeiro, porque o menor pode estar dentro dele
  FOR x IN SELECT id FROM usuario WHERE prefeitura_id = prefeitura AND NOT ve_custo AND apagada_em IS NULL ORDER BY length(btrim(nome)) DESC, id LOOP
    PERFORM apagar_conta(x.id, agora);
    contas := contas + 1;
  END LOOP;
  -- o digitado que é igual ao da conta da Bring só sai dos textos se foi marcado na lista
  FOR x IN SELECT DISTINCT btrim(v.valor) AS nome, length(btrim(v.valor)) AS tamanho FROM nome_digitado_na_compra v WHERE v.prefeitura_id = prefeitura
             AND NOT EXISTS (SELECT 1 FROM usuario u WHERE u.prefeitura_id = prefeitura AND u.apagada_em IS NULL AND nome_aparece_em(v.valor, u.nome)) ORDER BY 2 DESC, 1 LOOP
    PERFORM tirar_dos_textos(prefeitura, ARRAY[padrao_do_nome(x.nome)], '[nome retirado]');
  END LOOP;
  SELECT count(*) INTO nomes FROM nome_digitado_na_compra WHERE prefeitura_id = prefeitura;
  UPDATE campo_da_compra c SET valor = '[nome retirado]' FROM nome_digitado_na_compra v WHERE v.id = c.id AND v.prefeitura_id = prefeitura;
  saiu := jsonb_build_object('contas', contas, 'nomes_digitados', nomes, 'nomes_conferidos', tirados);
  UPDATE fim_do_teste SET apagado_em = now(), apagou = saiu WHERE prefeitura_id = prefeitura;
  RETURN saiu;
END
$c$;
REVOKE EXECUTE ON FUNCTION apagar_dados_do_teste(INTEGER, TEXT, TEXT[]) FROM PUBLIC;
