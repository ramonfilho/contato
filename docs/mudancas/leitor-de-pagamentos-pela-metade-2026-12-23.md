## Sem tag, 23/12/2026 (branch leitor-de-pagamentos-pela-metade-2026-12-23)

- A rodada das 05:00 dos pagamentos da prefeitura (`pagamentos.ler`) terminou pela metade nas 5 noites de 19 a 23/12. A leitura parava no
  primeiro mês que falhava e não pedia o seguinte. O registro dizia só "faltam 1", e a função terminava sem erro, então o alarme de
  erro do leitor não acendia. As rodadas pararam entre 62,8 e 71,9 s, o que combina com um pedido cortado pelo portal aos 60 s, mas o código
  da resposta não foi gravado.
- `contato/pagamentos_do_municipio.py`: a falta de resposta do portal (5xx, tempo esgotado, conexão caída) é tentada até 3 vezes, com 60 e
  180 s de pausa, quando o tempo da função deixa. O mês que não veio fica em `pendentes` com o motivo, e a leitura segue para o mês seguinte.
  A recusa (403, 429, teste de robô) continua parando tudo na primeira vez.
- `contato/lambdas/compras_leitor.py`: o motivo vai para o registro, e a rodada diária incompleta levanta erro depois de gravar o que leu.
  O alarme `carga-mapa-compras-leitor-com-erro`, que já existe, avisa por e-mail. A nuvem repete sozinha a chamada que falhou, até 2 vezes. A
  leitura do passado (com `desde`) volta incompleta sem erro, porque quem chamou lê a resposta e continua.
- `contato/leitura_do_piloto.py`: a `leitura.pagina` ganha o conjunto `pagamentos_a_credor`, só de leitura, para comparar mês a mês o banco
  com o portal.
- Sem migração e sem mudança na nuvem. Testes em `tests/test_pagamentos_do_municipio.py`.
