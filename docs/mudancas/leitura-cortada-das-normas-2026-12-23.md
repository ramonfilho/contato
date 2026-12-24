## Sem tag, 23/12/2026 (branch leitura-cortada-das-normas-2026-12-23)

- `contato/normas_atualizacao.py`: a página que chega cortada (a conexão cai no meio da resposta) é pedida mais uma vez, com a mesma
  pausa de 3 s. Se cair de novo, só aquela norma conta como falha, com o endereço, e a varredura segue. Antes, uma resposta cortada
  derrubava a varredura inteira, como na rodada à mão de 23/12/2026 às 08:39. A recusa do portal continua sem segunda tentativa.
