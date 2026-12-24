-- Migração do banco do piloto de compras (24/12/2026): o mesmo código do catálogo pode aparecer em duas linhas do pedido.
-- Por quê: a secretaria pede "maca fixa" e "maca com rodízio", e o catálogo pode ter um código só para as duas. A regra de item sem repetição
-- (migração 0035) recusava o pedido inteiro. Cada linha guarda o texto e a quantidade dela, e quem lê os itens lê por linha, na ordem do id.
-- Entrada: a tabela item_do_pedido. Saída: a mesma tabela sem a regra, com um índice pelo processo, que era o começo do índice da regra.
ALTER TABLE item_do_pedido DROP CONSTRAINT item_do_pedido_processo_id_tipo_codigo_key;
CREATE INDEX item_do_pedido_processo ON item_do_pedido (processo_id);
