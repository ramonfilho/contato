-- Migração 0071 do banco do piloto de compras (27/12/2026): o que cada artigo da lei obriga em uma compra, lido uma vez só (Decisão 335, 27/12/2026).
-- NÚMERO: 0071, o próximo livre depois da 0070 (a lei por parágrafo e inciso). A 0069 está reservada, e o aplicador de migrações recusa salto na numeração.
--
-- Por que duas tabelas novas: a dispositivo_da_lei guarda o texto da lei, e a exigencia_do_documento_da_compra guarda o que a Lei 14.133 pede do
-- documento, escrita à mão. Nenhuma das duas guarda o que um artigo obriga na compra, com o texto dele que foi lido.
-- Aqui só nascem tabelas. Nada do que existe muda.
--
-- Entrada: os artigos que os fatos da compra abrem (contato/dados/leis/fatos.json) e o texto deles na dispositivo_da_lei.
-- O que acontece: contato/leis_leitura.py, no Mac, lê o artigo e escreve as obrigações, e contato/leis_obrigacoes.py recusa o trecho que não está na lei.
-- Saída: uma linha por artigo lido, com a impressão digital do texto, e uma linha por obrigação. A obrigação vale enquanto a impressão dela é a do artigo de
-- hoje. Quando o artigo muda, a obrigação deixa de sair e o artigo volta para a fila de leitura. Nada é apagado nem corrigido à mão.
CREATE TABLE leitura_do_artigo (
    lei TEXT NOT NULL REFERENCES lei_guardada (chave),
    artigo TEXT NOT NULL,
    impressao TEXT NOT NULL CHECK (impressao ~ '^[0-9a-f]{64}$'),  -- a impressão digital do artigo inteiro, como ele foi lido
    modelo TEXT NOT NULL,                        -- quem leu
    lida_em TIMESTAMPTZ NOT NULL DEFAULT now(),
    obrigacoes INTEGER NOT NULL CHECK (obrigacoes >= 0),           -- zero diz que o artigo foi lido e não obriga nada em uma compra
    PRIMARY KEY (lei, artigo, impressao)
);

CREATE TABLE obrigacao_da_lei (
    id BIGSERIAL PRIMARY KEY,
    lei TEXT NOT NULL,
    artigo TEXT NOT NULL,
    impressao TEXT NOT NULL,
    dispositivos TEXT[] NOT NULL,                -- onde o trecho está: caput, § 2º, "§ 1º, II"
    trecho TEXT NOT NULL,                        -- cópia literal da lei
    obriga TEXT NOT NULL,                        -- o que é obrigatório, em uma frase
    quem TEXT NOT NULL CHECK (quem IN ('produto', 'empresa', 'trabalhador', 'municipio')),
    quando TEXT NOT NULL,                        -- a compra em que ela vale
    quando_nao TEXT NOT NULL,                    -- a compra parecida em que ela não vale
    fatos TEXT[] NOT NULL CHECK (cardinality(fatos) > 0),          -- os fatos sem os quais ela não vale
    frase TEXT NOT NULL,                         -- a frase para o termo de referência
    FOREIGN KEY (lei, artigo, impressao) REFERENCES leitura_do_artigo (lei, artigo, impressao),
    CONSTRAINT obrigacao_da_lei_uma_vez UNIQUE (lei, artigo, impressao, trecho, obriga)
);
