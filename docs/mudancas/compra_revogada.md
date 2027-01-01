## Sem tag, 31/12/2026 (branch compra_revogada)

- A compra revogada, anulada ou suspensa deixa de servir de modelo (Decisão 167). Ela sai da busca das compras parecidas, da lista do Trocar e do que
  o redator lê. A regra olha a situação de hoje: a suspensa que volta a valer no Portal Nacional volta sozinha.
- O Portal Nacional ainda mostra como "Divulgada" compras que pararam. Elas ficam em `contato/compras_que_pararam.toml`, com 19 publicações, tiradas do
  levantamento de 31/12/2026. O começo do arquivo diz como a lista cresce.
- A lista vale por publicação. A compra que parou e foi publicada de novo continua servindo pela publicação nova.
- A compra que parou depois de escolhida conta como não escolhida, e a página pergunta de novo.
- A lista entra no pacote da nuvem, e a montagem para quando ela falta.
- Nenhum banco, tabela, migração ou recurso novo na nuvem.
- Testes: `tests/test_compras_que_pararam.py`.
