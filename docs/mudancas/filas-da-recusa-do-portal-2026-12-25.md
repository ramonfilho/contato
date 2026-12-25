## Sem tag, 25/12/2026 (branch filas-da-recusa-do-portal-2026-12-25)

- Uma regra só para o item que o portal recusa, em `carga_mapa/recusa_do_portal.py`. A primeira recusa para a rodada e manda o item para o fim da fila. A segunda, noutra rodada, põe o item na lista
  visível, e a rodada segue no próximo e avisa alguém no fim. O item da lista sempre volta: a espera começa em 1 dia e dobra até 7. Dois recusados seguidos, o 429 e a página de verificação
  param a rodada.
- O arquivo só usa a biblioteca padrão, porque vai também na imagem dos leitores da captação, que não leva o pacote `contato`.
- Testes: `tests/test_recusa_do_portal.py`.
