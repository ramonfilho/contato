## Sem tag, 28/12/2026 (branch pendencia-de-portal)

- A leitura que espera um portal de fora voltar deixa de segurar o lote seguinte (Decisão 341, opção A). A regra está em `scripts/pendencia_de_portal.py` e vale só para o
  leitor dos pagamentos (`carga-mapa-compras-leitor`). O roteiro da fila faz um pedido ao portal logo antes de publicar, de até 90 s, e grava a hora e a
  resposta no registro do lote. Quando essa resposta é erro 5xx ou tempo esgotado, e um pedido feito na conferência cai do mesmo jeito, o lote fecha em
  `saida 4`, com a função, a hora e a resposta do portal. Uma falha nossa na versão nova continua segurando o lote, em qualquer operação do leitor,
  como a rotina do plano anual (`plano.rotina`).
- A publicação seguinte sai com a pendência aberta e a confere de novo. A rodada certa fecha a pendência. A falha com o portal no ar para a publicação.
- Quem usa a regra é o roteiro da fila, que mora fora do repositório e guarda uma cópia do arquivo ao lado dele. Nada muda na nuvem.
- Testes: `tests/test_pendencia_de_portal.py`, que também confere o texto que o leitor escreve quando o portal cai.
