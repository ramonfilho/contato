-- Migração 0080 do banco do piloto de compras (02/01/2027): o que a IA recebeu e respondeu em cada chamada.
-- NÚMERO: a 0079 é da limpeza do dado de teste, que sobe antes. Esta não usa nada dela.
-- Para que serve: quem confere a IA precisa ver a pergunta, a lista que ela leu, a resposta e com que versão da instrução isso saiu. Até aqui a linha guardava só os tokens e o custo.
-- Quem grava: contato/chamadas_de_ia.py, com o texto que chega de carga_mapa/rodada.py. O CPF sai antes. O código de antes não conhece as colunas e segue gravando a linha sem elas.
-- Quem lê: nenhuma tela e nenhuma operação do sistema devolve estas colunas. O papel que lê em nome da pessoa (compras_acesso) não tem permissão nesta tabela.
-- As respostas à mesma pergunta, no mesmo pedido, têm o mesmo resumo, e o texto do que a IA recebeu fica só na primeira.
-- DESFAZER: scripts/desfaz_o_banco_ate_a_0079.sql.
ALTER TABLE chamada_de_ia
  ADD COLUMN versao_da_instrucao TEXT CHECK (versao_da_instrucao ~ '^[0-9a-f]{16}$'),                 -- o resumo do texto da instrução, que está no código
  ADD COLUMN resumo_do_que_a_ia_recebeu TEXT CHECK (resumo_do_que_a_ia_recebeu ~ '^[0-9a-f]{16}$'),
  ADD COLUMN o_que_a_ia_recebeu TEXT,                                                                 -- a pergunta com a lista, letra por letra
  ADD COLUMN o_que_a_ia_respondeu TEXT;
