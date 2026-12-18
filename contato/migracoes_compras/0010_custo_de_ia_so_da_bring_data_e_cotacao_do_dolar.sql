-- O relatório de custo de IA é visto só pela Bring Data (18/12/2026). A permissão fica no usuário: ve_custo começa falso para
-- todo mundo, e só o cadastro (scripts/compras_cria_usuario.py --custo) liga, e só para o papel central. O setor central da
-- prefeitura e as secretarias nascem sem a permissão e não a ganham por nenhum caminho da tela.
ALTER TABLE usuario ADD COLUMN ve_custo BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE usuario ADD CONSTRAINT usuario_ve_custo_so_central CHECK (NOT ve_custo OR papel = 'central');

-- A cotação PTAX (venda, fechamento) do Banco Central que o relatório usa no dia de cada chamada. Uma linha por dia pedido:
-- fim de semana e feriado guardam a data da última cotação publicada, e assim a mesma data não é buscada de novo.
CREATE TABLE cotacao_dolar (
  data_pedida TEXT PRIMARY KEY CHECK (data_pedida ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'),
  data_publicada TEXT NOT NULL CHECK (data_publicada ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' AND data_publicada <= data_pedida),
  venda NUMERIC(10, 4) NOT NULL CHECK (venda > 0)
);
