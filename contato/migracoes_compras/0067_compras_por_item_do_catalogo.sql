-- Migração 0067 do banco do piloto de compras (27/12/2026): o que os órgãos do país já compraram, por item do Catálogo Federal.
-- NÚMERO: da 0058 à 0066 são de pacotes que ainda não chegaram (tests/migracoes_reservadas.py). O código de produção recusa a numeração com salto, então esta só sobe depois deles, ou renumerada.
-- Para que serve: a pessoa escreve "durex" e o Catálogo escreve FITA ADESIVA. Quem já comprou a mesma coisa descreveu a compra com as palavras dela e informou o código do item, e a escolha do
-- item do Novo pedido usa essas compras como ponte (contato/compras_por_item.py).
-- Entrada: os arquivos mensais das compras homologadas, no repositório de dados abertos do governo federal. Cada mês é um lote, que entra inteiro ou é trocado inteiro.
-- Quem grava: contato/compras_por_item.py, gravar_o_mes, chamado por contato/jobs/chegada_das_compras_por_item.py. Quem lê: a mesma peça, finalistas.
CREATE TABLE lote_das_compras_por_item (
    lote TEXT PRIMARY KEY CHECK (lote ~ '^(\d{4}-\d{2}|catalogo \d+)$'),      -- o mês das compras, ou uma leva de descrições do Catálogo, que não se troca
    tamanho BIGINT NOT NULL,                                    -- bytes do arquivo do governo: quando muda, o mês é lido de novo
    com_texto INTEGER NOT NULL,                                 -- quantas linhas de compra_do_item ele tem
    servicos BOOLEAN[] NOT NULL,                                -- os itens comprados no mês, e quantos órgãos compraram cada um: é o que se desconta quando o mês é trocado
    codigos INTEGER[] NOT NULL,
    orgaos INTEGER[] NOT NULL,
    carregado_em TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE compra_do_item (
    id INTEGER PRIMARY KEY,
    lote TEXT NOT NULL REFERENCES lote_das_compras_por_item (lote) ON DELETE CASCADE,
    servico BOOLEAN NOT NULL,                                   -- falso: material
    codigo INTEGER NOT NULL,
    do_catalogo BOOLEAN NOT NULL,                               -- verdadeiro: a linha é a descrição de um item que alguém já comprou, uma por item
    orgaos INTEGER NOT NULL,                                    -- quantos órgãos escreveram este texto no mês. Na linha do Catálogo, quantos compraram o item, somados mês a mês
    texto TEXT NOT NULL
) WITH (fillfactor = 90);
CREATE INDEX compra_do_item_lote ON compra_do_item (lote);
CREATE UNIQUE INDEX compra_do_item_catalogo ON compra_do_item (codigo, servico) WHERE do_catalogo;
CREATE TABLE palavra_das_compras (
    palavra TEXT NOT NULL,                                      -- sem acento e no singular
    lote TEXT NOT NULL REFERENCES lote_das_compras_por_item (lote) ON DELETE CASCADE,
    quantas INTEGER NOT NULL,                                   -- em quantas linhas do lote ela está
    linhas INTEGER[] NOT NULL,                                  -- compra_do_item.id
    pesos SMALLINT[] NOT NULL,                                  -- o peso da palavra em cada linha, em milésimos: a palavra vale mais num texto curto
    PRIMARY KEY (palavra, lote)
);
CREATE INDEX palavra_das_compras_lote ON palavra_das_compras (lote);
