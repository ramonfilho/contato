## Sem tag, 23/12/2026 (branch outros-orgaos-voto-de-3-2026-12-23)

- A busca em outros órgãos pergunta ao modelo 3 vezes ao mesmo tempo e fica com a maioria (Decisão 218), como a página de Contagem já faz. A
  pergunta continua a mesma. Quando cada resposta cita uma compra diferente, vale a mais citada, e no empate a primeira da lista.
- O limite da resposta do modelo vai de 1.000 para 3.000 tokens. A mais longa de 1.107 respostas com 20 e 30 compras teve 2.080. Vale também para a
  base de leitura, que usa a mesma pergunta.
- O modelo lê 30 compras em vez de 20: variável nova `busca_de_fora_le_30`, ligada (Decisão 219). No julgamento cego foi a única forma a passar na régua,
  com 36, 36 e 35 de 41. A `busca_de_fora_reserva_8` (8 dos lugares são das compras de maior nota de qualquer estado) fica desligada.
- Nessa busca, cada resposta do modelo pode levar até 15 s em vez de 8, porque a mais longa com 30 compras levou uns 8,4 s. A página espera 25 s.
- Nenhum banco, tabela, migração ou recurso novo na nuvem.
