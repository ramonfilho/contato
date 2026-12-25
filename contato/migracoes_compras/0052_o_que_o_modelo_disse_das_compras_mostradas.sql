-- Migração do banco do piloto de compras (25/12/2026): o que o modelo disse de cada compra que o servidor viu ao escolher.
-- Para que serve: cada cartão da página das compras parecidas diz se a compra é a mesma coisa que o pedido, parecida ou sem relação com ele. O Trocar relê as compras que estavam na tela
-- pela chave, sem perguntar ao modelo outra vez, e saía sem essa etiqueta, porque a escolha só guardava as chaves.
-- Como se prova: tests/test_compras_para_escolher.py.
--
-- Entrada: a tabela escolha_da_compra_parecida (migração 0044).
-- O que acontece: nasce uma coluna com a relação de cada uma das mostradas, na mesma ordem. Nas escolhas que já existem ela fica vazia, e o texto vazio dentro da lista é a compra de que o
-- modelo não falou.
-- Saída: a mesma tabela. Quem já podia gravar a escolha pode gravar a coluna, e quem a lia continua lendo.
ALTER TABLE escolha_da_compra_parecida ADD COLUMN relacoes TEXT[] NOT NULL DEFAULT '{}' CHECK (relacoes <@ ARRAY['igual', 'parecida', 'nenhuma', '']);
GRANT INSERT (relacoes) ON escolha_da_compra_parecida TO compras_acesso;
