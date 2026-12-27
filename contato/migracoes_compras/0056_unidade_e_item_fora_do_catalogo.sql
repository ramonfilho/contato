-- Migração 0056 do banco do piloto de compras (26/12/2026): cada item do pedido guarda a unidade, e pode ficar sem item do Catálogo Federal.
-- NÚMERO: a 0054 e a 0055 são da PR 431. O código de produção recusa a numeração com salto, então esta só sobe com ela ou depois dela, ou renumerada.
-- Para que serve: 40 de papel podem ser 40 folhas ou 40 caixas, e o formulário do decreto municipal 361/2021 pede a unidade (Decisão 258). E quando o
-- catálogo não tem o que a secretaria pediu, o pedido segue com o texto dela, em vez de prender a pessoa a um item errado (Decisão 69).
-- Entrada: a tabela item_do_pedido (migração 0035). Quem grava: contato/processo_da_compra.py, abrir_pedido.
-- Saída: a coluna unidade, vazia nos pedidos de antes, porque ninguém a disse. O tipo, o código e a descrição do catálogo vêm os três ou nenhum.
ALTER TABLE item_do_pedido
  ADD COLUMN unidade TEXT CHECK (length(unidade) BETWEEN 1 AND 40),
  ALTER COLUMN tipo DROP NOT NULL,
  ALTER COLUMN codigo DROP NOT NULL,
  ALTER COLUMN descricao DROP NOT NULL,
  ADD CONSTRAINT item_do_catalogo_inteiro_ou_nenhum CHECK (num_nonnulls(tipo, codigo, descricao) IN (0, 3));
GRANT INSERT (unidade) ON item_do_pedido TO compras_acesso;
