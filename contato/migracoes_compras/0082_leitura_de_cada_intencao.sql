-- Migração 0082 do banco do piloto de compras (02/01/2027): a data da última leitura boa dos itens de cada intenção de registro de preços, e quantas ficaram sem leitura em cada consulta.
-- Por que existe: a cópia relê todas as intenções uma vez por dia útil. Quando os itens de uma não chegam inteiros, fica o que havia, e a página precisa dizer de quando é.
-- Quem grava e lê: contato/intencoes_de_registro.py. Precisa da 0081. DESFAZER: scripts/desfaz_o_banco_ate_a_0081.sql.
-- As duas colunas que saem são da cópia, que se refaz lendo o governo: o valor servia para adivinhar o que mudou, e o título não aparece em lugar nenhum.
ALTER TABLE intencao_de_registro_de_precos
  ADD COLUMN lida_em DATE,                                        -- o dia em que os itens chegaram inteiros pela última vez. Vazia enquanto nunca chegaram
  ADD COLUMN tentada_em DATE,                                     -- o dia da última tentativa. Maior que lida_em quer dizer que a última falhou
  DROP COLUMN valor,
  DROP COLUMN titulo;
ALTER TABLE consulta_as_intencoes ADD COLUMN sem_leitura INTEGER NOT NULL DEFAULT 0 CHECK (sem_leitura >= 0);      -- quantas intenções no prazo estavam sem leitura quando a compra consultou
GRANT INSERT (sem_leitura) ON consulta_as_intencoes TO compras_acesso;
