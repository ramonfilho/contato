-- 0005_mensagem_produto.sql: a mensagem guarda o produto que ela oferece (17/11/2026).
-- A trava da venda (contato/envio.py, PAPEIS_FORA_DA_VENDA) é por produto, e ela roda na hora do envio, quando só existe
-- a linha da mensagem. Até a 0004 a mensagem não sabia o produto (ela não aponta para oportunidade, e o eleito de 2022 não
-- tem órgão, só a UF), então a trava valia em toda mensagem da venda. A coluna guarda o identificador do catálogo
-- instancias/produtos.toml, na mesma grafia de oportunidade.produto. Ela é nula na mensagem que oferece o portfólio
-- inteiro, na resposta que não fala de um produto só, em toda mensagem do partido e nas linhas que já existem, e a
-- trava continua valendo para a mensagem sem produto. Quem confere se o produto está no catálogo é envio.registrar,
-- porque o catálogo mora num arquivo. Vale igual para o banco venda e o banco partido.

ALTER TABLE mensagem ADD COLUMN produto TEXT CHECK (produto !~ '[^a-z0-9_]' AND length(produto) >= 2);
