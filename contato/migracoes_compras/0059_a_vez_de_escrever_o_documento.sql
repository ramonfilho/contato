-- A vez de escrever o documento (27/12/2026): só uma rodada do redator escreve cada documento por vez.
-- Por quê: a nuvem pode entregar o mesmo pedido duas vezes, e a tela chama de novo quando acha que parou. Sem a vez, duas rodadas pagariam o modelo pelo mesmo texto.
-- vez_de é a rodada que escreve agora, e vez_ate é até quando ela vale sem ser renovada. A rodada que morreu perde a vez sozinha.
ALTER TABLE documento_do_processo
  ADD COLUMN vez_de TEXT CHECK (length(vez_de) BETWEEN 1 AND 120),
  ADD COLUMN vez_ate TEXT,
  ADD CONSTRAINT a_vez_tem_prazo CHECK ((vez_de IS NULL) = (vez_ate IS NULL));
GRANT UPDATE (vez_de, vez_ate) ON documento_do_processo TO compras_acesso;
