-- Migração 0033 (20/12/2026, número provisório: a fila renumera na publicação): as palavras e as formas do objeto de cada compra
-- passam a ficar guardadas na própria compra, com índice, em vez de serem calculadas a cada busca.
--
-- Regra do Ramon, 20/12/2026: "uma busca deve levar até 2 segundos. Preferencialmente menos de 1 segundo."
-- A busca de dentro (contato/base_de_leitura.py, buscar) leva de 325 a 512 ms dentro da função, e quase todo o tempo é o
-- compras_da_base, que roda o to_tsvector do objeto de cada compra, duas vezes (palavras e formas), a cada pedido.
--
-- palavras_do_objeto: as palavras do objeto pela normalização da busca da tela (sem acento, plural no singular, radical do
--   dicionário português). É o que base_de_leitura.palavras() calculava, antes do corte de palavra curta e de palavra com algarismo,
--   que o código continua fazendo na leitura para a nota sair igual.
-- formas_do_objeto: as mesmas palavras antes do radical (to_tsvector 'simple'), o que base_de_leitura.formas() calculava.
-- Colunas geradas: o banco refaz as duas sempre que o objeto muda (a carga da compra, a busca fora de Contagem, qualquer gravador),
--   e elas não podem sair diferentes do objeto. Nenhuma linha é apagada, e nenhum valor existente muda.
-- O índice GIN serve a procura de compra por palavra em comum (operador &&) dos próximos pacotes. A busca de hoje ainda lê todas as
--   compras com parte vigente, porque o sinal precisa de quantas compras de Contagem existem e da mais parecida mesmo com nota zero.

ALTER TABLE compra_publicada_do_orgao
  ADD COLUMN palavras_do_objeto TEXT[] GENERATED ALWAYS AS
    (coalesce(tsvector_to_array(to_tsvector('portuguese', normaliza_busca(coalesce(objeto, '')))), '{}'::text[])) STORED,
  ADD COLUMN formas_do_objeto TEXT[] GENERATED ALWAYS AS
    (coalesce(tsvector_to_array(to_tsvector('simple', normaliza_busca(coalesce(objeto, '')))), '{}'::text[])) STORED;

CREATE INDEX compra_publicada_do_orgao_palavras ON compra_publicada_do_orgao USING gin (palavras_do_objeto);
