## Sem tag, 25/12/2026 (branch totais-declarados-2026-12-25)

- O registro da rodada traz, em `declarados`, o menor e o maior total que o Portal Nacional declarou para cada dia de cada lista, com toda resposta contada, até a que a leitura jogou fora. Vale para o leitor de 15 minutos, o de hora em hora, a releitura das 6h às 11h, os contratos, o leitor dos contratos antigos e as assinaturas dos editais. Um menor muito abaixo do maior no mesmo dia é um total errado para menos. Nenhuma linha nova: o campo entra no resumo que cada leitor já escreve.
- Três proteções da leitura ganham o teste que faltava: a espera da lista vazia que recomeça quando ela mostra compra, na releitura dos dias fechados e na das 6h às 11h, e o dia que mostrou uma página cheia num lote perdido, que não fecha vazio sem prova.
- O comentário que diz o que a conta não vê ganha os três limites: a troca entre dois pedidos, a compra que entra depois do último pedido e o total declarado errado para menos, com página vazia no meio ou sem.
- Nenhuma regra de leitura muda. Sem migração e sem mudança no Terraform.
