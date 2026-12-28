-- Migração 0069 do banco do piloto de compras (27/12/2026): o lugar onde a lei fica guardada inteira, uma linha por parágrafo, inciso e
-- alínea, com o texto literal. A Decisão 335 (27/12/2026) escolheu a lei inteira dentro do sistema, consultada pelos fatos de cada compra.
-- NÚMERO: 0069, o seguinte ao da 0068, que é a última no ar. A reserva da 0069 para uma volta de emergência do lote 31 não foi usada.
--
-- Por que duas tabelas novas, e não a norma e a norma_artigo: aquelas guardam o artigo inteiro num texto só, sem o parágrafo, sem o endereço oficial
-- e sem a impressão digital, e só aceitam lei e decreto. O código que está no ar quebraria em normas.estado com uma linha de resolução da Anvisa.
-- Aqui só nascem tabelas, e a função documentos_parados (0059) deixa de atender a qualquer usuário do banco. O resto do que existe fica igual.
--
-- Entrada: o texto que contato/leis_fontes.py lê nos portais oficiais e o texto dos decretos que a norma_artigo já guarda.
-- O que acontece: contato/leis_guardadas.py compara a impressão digital de cada dispositivo com a guardada e só grava o que mudou. O texto trocado
-- continua na tabela, com em_vigor falso e o dia em que saiu. Nada é apagado, porque o usuário do ar não tem DELETE.
-- Saída: lei_guardada (uma linha por norma) e dispositivo_da_lei (uma linha por redação de cada dispositivo). As duas valem para todas as prefeituras,
-- e por isso não têm regra de acesso por prefeitura. O decreto de um município diz em vale_em de qual município ele é.
CREATE TABLE lei_guardada (
    chave TEXT PRIMARY KEY,                      -- lei-14133-2021, lei-complementar-123-2006, resolucao-anvisa-682-2022, norma-regulamentadora-6-1978
    tipo TEXT NOT NULL CHECK (tipo ~ '^[a-z][a-z_]{2,39}$'),
    numero INTEGER NOT NULL CHECK (numero > 0),
    ano INTEGER NOT NULL CHECK (ano > 1800),
    esfera TEXT NOT NULL CHECK (esfera IN ('federal', 'estadual', 'municipal')),
    vale_em TEXT NOT NULL,                       -- Brasil, Minas Gerais ou o nome do município
    nome TEXT NOT NULL,                          -- como se cita: Lei 14.133/2021, RDC 682/2022, NR-6
    ementa TEXT,
    fonte TEXT NOT NULL,                         -- de onde o texto veio: normas.leg.br, Câmara, Anvisa, Ministério do Trabalho
    endereco TEXT NOT NULL,                      -- o endereço oficial da norma
    em_vigor BOOLEAN NOT NULL,
    artigos INTEGER NOT NULL,                    -- quantos artigos (ou itens, na norma regulamentadora) têm texto em vigor
    dispositivos INTEGER NOT NULL,               -- quantas linhas em vigor
    impressao TEXT NOT NULL,                     -- a impressão digital do texto inteiro em vigor
    lida_em TEXT NOT NULL,                       -- AAAA-MM-DD da leitura que trouxe o texto de hoje
    conferida_em TEXT NOT NULL                   -- AAAA-MM-DD da última leitura na fonte, com ou sem mudança
);
CREATE INDEX lei_guardada_por_numero ON lei_guardada (numero, ano);

CREATE TABLE dispositivo_da_lei (
    id BIGSERIAL PRIMARY KEY,
    lei TEXT NOT NULL REFERENCES lei_guardada (chave),
    artigo TEXT NOT NULL,                        -- 6, 44-A, 24.3.1 (o item da norma regulamentadora) ou Anexo III
    dispositivo TEXT NOT NULL,                   -- caput, § 2º, "§ 1º, II", "XXIII, a", parágrafo único
    ordem INTEGER NOT NULL,                      -- a posição no texto da norma
    rotulo TEXT NOT NULL,                        -- como a fonte escreve: "Art. 6º", "§ 2º", "II –", "a)"
    texto TEXT NOT NULL,                         -- o texto literal, sem o rótulo
    parte TEXT,                                  -- o título, o capítulo e a seção onde o artigo está
    nota TEXT,                                   -- o que a fonte diz da redação: Redação dada pela Lei 15.266/2025
    endereco TEXT NOT NULL,                      -- o endereço oficial do dispositivo ou, quando a fonte não tem, o da norma
    lida_em TEXT NOT NULL,                       -- AAAA-MM-DD da leitura que trouxe este texto
    em_vigor BOOLEAN NOT NULL,
    situacao TEXT NOT NULL CHECK (situacao IN ('em_vigor', 'alterado', 'revogado', 'vetado', 'saiu_da_fonte')),
    saiu_em TEXT,                                -- AAAA-MM-DD em que o texto deixou de ser o de hoje
    impressao TEXT NOT NULL CHECK (impressao ~ '^[0-9a-f]{64}$'),  -- sha256 do texto, com os espaços e as quebras de linha igualados
    busca tsvector GENERATED ALWAYS AS (to_tsvector('portuguese'::regconfig,
        translate(lower(coalesce(parte, '') || ' ' || texto), 'áàâãäéèêëíìîïóòôõöúùûüçñ', 'aaaaaeeeeiiiiooooouuuucn'))) STORED,
    CONSTRAINT dispositivo_da_lei_redacao UNIQUE (lei, artigo, dispositivo, impressao),
    CONSTRAINT dispositivo_da_lei_vigencia CHECK (em_vigor = (situacao = 'em_vigor'))
);
CREATE UNIQUE INDEX dispositivo_da_lei_uma_em_vigor ON dispositivo_da_lei (lei, artigo, dispositivo) WHERE em_vigor;
CREATE INDEX dispositivo_da_lei_na_ordem ON dispositivo_da_lei (lei, ordem) WHERE em_vigor;
CREATE INDEX dispositivo_da_lei_busca ON dispositivo_da_lei USING GIN (busca) WHERE em_vigor;

-- O fecho da documentos_parados (0059, linha 14). Ela passa por cima da regra de quem vê o quê, e nasceu aberta a qualquer usuário do banco. Agora só quem a criou e o usuário do ar
-- a chamam, e quem dá a permissão a ele é a função conceder (contato/lambdas/compras_migracao.py), que roda logo depois das mudanças, como nas outras duas funções do mesmo jeito.
REVOKE EXECUTE ON FUNCTION documentos_parados(TEXT) FROM PUBLIC;
