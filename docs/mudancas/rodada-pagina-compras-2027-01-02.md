## Sem tag, 02/01/2027 (branch rodada-pagina-compras-2027-01-02)

**Na lista Compras, quem abriu o pedido vê Cancelar o pedido ao lado de Documentos.**

- A tela pergunta antes de cancelar. O pedido cancelado vai para o grupo Cancelados, no fim da lista, e os documentos dele ficam guardados.
- Quem pode cancelar continua em `pode_cancelar`, em `contato/troca_do_item.py`: só a conta que abriu, até a compra ficar pronta para publicar. O servidor confere de novo.
- O cancelamento não espera mais a migração 0077, porque grava só em `campo_da_compra`. O Editar pedido continua esperando.
- `na_lista`, em `contato/onde_parou.py`, ganhou o campo `cancela`. Tela e função do banco sobem juntas.
