## Sem tag, 23/12/2026 (branch cinco-copias-do-sentido-2026-12-23)

- A função do vetor de sentido fica com 5 cópias acordadas em vez de 1 (Decisão 202, Ramon: "202, sim."). Com uma só, o segundo servidor que procurava
  ao mesmo tempo esperava uns 10 s.
- O relógio `carga-mapa-compras-toque-sentido`, de 5 em 5 minutos, passa a chamar a função `carga-mapa-compras-copia` com
  `{"op": "copias_do_sentido.acordar"}`. Ela manda 5 toques juntos (`contato/copias_do_sentido.py`, `nuvem.invocar_juntas`), cada um segura a sua cópia
  por 0,4 s, e a resposta traz o nome dela. O registro diz quantas cópias diferentes responderam.
- O toque agora calcula um vetor, porque a cópia que só carregava o modelo levava até 21,7 s no primeiro pedido.
- O porteiro da publicação deixa esse relógio de fora, como os outros dois toques.
- Custo calculado: perto de US$ 2,00 por mês com 5 cópias, e US$ 0,42 com 1 (`custo_por_mes`).
- Nenhum recurso, permissão, banco ou migração nova. A imagem da função do modelo é montada de novo na publicação.
- Testes: `tests/test_copias_do_sentido.py`, `tests/test_sentido_da_imagem.py` e `tests/test_porteiro_leitores.py`.
