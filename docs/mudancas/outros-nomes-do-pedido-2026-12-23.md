## Sem tag, 23/12/2026 (branch outros-nomes-do-pedido-2026-12-23)

- Chave nova `busca_de_fora_outros_nomes`, desligada: na busca em outros órgãos, o modelo escreve de 3 a 5 outros nomes do pedido, ao mesmo tempo que a
  primeira busca roda, e a busca roda também com eles. As compras que só os nomes acham entram nos lugares que a busca do pedido deixou.
- As chaves `busca_de_fora_le_30` e `busca_de_fora_reserva_8` juntas dão 22 compras na ordem de hoje mais 8 de maior nota. A segunda segue desligada.
- Se os nomes falham ou passam de 2,5 s, a busca segue só com o pedido. Nada muda no ar até o julgamento cego dizer qual forma liga.
