## Sem tag, 23/12/2026 (branch outros-orgaos-voto-de-3-2026-12-23)

- A busca em outros órgãos pergunta ao modelo 3 vezes ao mesmo tempo e fica com a maioria (Decisão 218), como a página de Contagem já faz. A
  pergunta continua a mesma. Quando cada resposta cita uma compra diferente, vale a mais citada, e no empate a primeira da lista.
- O limite da resposta do modelo vai de 1.000 para 3.000 tokens. A mais longa de 1.107 respostas com 20 e 30 compras teve 2.080. Vale também para a
  base de leitura, que usa a mesma pergunta.
- Duas variáveis novas do Terraform, desligadas: `busca_de_fora_le_30` (o modelo lê 30) e `busca_de_fora_reserva_8` (8 dos lugares são das compras de
  maior nota de qualquer estado). O julgamento cego diz qual liga.
- Nenhum banco, tabela, migração ou recurso novo na nuvem.
