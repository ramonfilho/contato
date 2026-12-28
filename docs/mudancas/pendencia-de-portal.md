## Sem tag, 28/12/2026 (branch pendencia-de-portal)

- A leitura que espera um portal de fora voltar deixa de segurar o lote seguinte (Decisão 341, opção A). A regra está em `scripts/pendencia_de_portal.py` e vale só para o
  leitor dos pagamentos (`carga-mapa-compras-leitor`). A última rodada antes do lote tem de ter caído com erro 5xx ou tempo esgotado do portal, e um pedido
  feito na hora pelo `curl` tem de cair do mesmo jeito. Com as duas provas o lote fecha em `saida 4`, com a função, a hora e a resposta do portal.
- A publicação seguinte sai com a pendência aberta e a confere de novo. A rodada certa fecha a pendência. A falha com o portal no ar para a publicação.
- Quem usa a regra é o roteiro da fila, que mora fora do repositório e guarda uma cópia do arquivo ao lado dele. Nada muda na nuvem.
- Testes: `tests/test_pendencia_de_portal.py`, que também confere o texto que o leitor escreve quando o portal cai.
