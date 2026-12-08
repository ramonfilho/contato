-- 0007_publicacao_contrato.sql: três colunas que o contrato do PNCP pede na tabela publicacao (08/12/2026).
-- A lista de contratos do Portal Nacional de Contratações Públicas traz, em cada contrato, o número de controle da
-- compra que deu origem a ele, o tipo do instrumento e os números que formam o endereço da página do contrato no
-- Portal. A tabela da 0006 não tinha onde guardar os três.
-- chave_compra liga o contrato (ou a ata) à linha da compra na mesma tabela e na mesma fonte, por valor e sem chave
-- estrangeira, porque o contrato de uma compra antiga chega sem a compra estar na base.
-- link_fonte é a página da publicação na própria fonte. A coluna link_origem continua sendo o endereço no sistema
-- onde o órgão publicou, que a lista de contratos não traz.
-- tipo separa o contrato do empenho: na página medida em 08/12/2026, 245 dos 500 itens da lista eram empenho.
-- A migração só acrescenta coluna e índice, e as linhas que já existem ficam com as três colunas nulas.

ALTER TABLE publicacao ADD COLUMN chave_compra TEXT CHECK (chave_compra IS NULL OR chave_compra <> '');  -- a chave_origem, na mesma fonte, da compra que deu origem ao contrato ou à ata
ALTER TABLE publicacao ADD COLUMN link_fonte TEXT;  -- o endereço da publicação na própria fonte (no PNCP, a página do contrato no Portal)
ALTER TABLE publicacao ADD COLUMN tipo TEXT;        -- o tipo do instrumento como a fonte escreveu (no PNCP: Contrato (termo inicial), Empenho, Carta Contrato)

-- A consulta do estado do órgão sai do contrato para a compra de origem por esta coluna.
CREATE INDEX idx_publicacao_chave_compra ON publicacao (fonte, chave_compra);
