## Sem tag, 23/12/2026 (branch le-20-compras-2026-12-23)

- Na busca em outros órgãos, o modelo passa a ler 20 compras em vez de 10 (Decisão 206): a variável do Terraform `busca_de_fora_le_20` vai a `true`.
  No julgamento cego de 23/12/2026, a compra certa ficou entre as 3 em 37, 36 e 36 de 41 pedidos, contra 33, 35 e 33 com 10.
- O custo do modelo vai de US$ 0,00038 para US$ 0,00057 por pedido. O tempo mediano dele foi de 1,21 s para 1,23 s, medido do Mac.
- As compras de Minas continuam entrando primeiro na lista (Decisão 17). Para voltar às 10, a variável volta a `false`.
