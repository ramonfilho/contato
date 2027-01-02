## Sem tag, 02/01/2027 (branch migracoes-do-editar-pedido-2027-01-02)

**As migrações do Editar pedido, antes da tela.**

- 0077: tabela `troca_do_item`, a função que põe a troca no pedido e a coluna `item_do_pedido.sem_ia`.
- 0078: coluna `item_do_pedido.saiu_em`, e a regra de leitura esconde a linha que saiu do pedido.
- Elas só acrescentam. O código que está no ar não grava em nada disso, e todo pedido continua igual.
- Para desfazer: `scripts/desfaz_o_banco_ate_a_0076.sql`.
