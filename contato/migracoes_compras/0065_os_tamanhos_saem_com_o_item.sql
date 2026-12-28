-- Migração 0065 do banco do piloto de compras (27/12/2026): os tamanhos de um item do pedido saem junto com o item.
-- Por quê: a 0064 ligou os tamanhos ao item sem dizer o que acontece quando ele sai, e a limpeza do dado de teste (apagar_dado_de_teste, migração 0051) parava em toda compra de
-- teste com tamanhos. As outras tabelas ligadas ao item já fazem assim (0058 e 0061). A tabela nasce vazia na 0064, e nenhum dado sai aqui.
-- NÚMERO: a 0065 era da limpeza de uma prova (rascunho 447), que fica no pacote dela, com número novo.
-- Como se prova: tests/test_banco_na_frente.py.
ALTER TABLE complemento_do_pedido DROP CONSTRAINT complemento_do_pedido_item_id_fkey;
ALTER TABLE complemento_do_pedido ADD CONSTRAINT complemento_do_pedido_item_id_fkey FOREIGN KEY (item_id) REFERENCES item_do_pedido (id) ON DELETE CASCADE;
