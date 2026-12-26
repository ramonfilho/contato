## Sem tag, 25/12/2026 (branch busca-de-fora-com-todos-os-nomes-2026-12-25)

- A busca em outros órgãos passa a usar todos os nomes diferentes que o modelo deu à coisa nas 5 respostas, uns 8 por pedido, e não só os 3 mais ditos. Num pedido da medida independente de
  25/12/2026 um dos 3 mudou de uma rodada para a outra, e 2 das 3 compras certas nem entraram na lista que o modelo lê.
- Os 3 mais ditos continuam fazendo a lista, que sai igual à de antes. Os outros só acrescentam, no fim dela, até 6 compras que os 3 não acham (`NOMES_DA_FRENTE` e `MAIS_DOS_OUTROS`, em
  `contato/entrega_do_edital_de_fora.py`). Procurar com todos por igual mexia na lista inteira e piorava a medida.
- Nenhuma pergunta nova ao modelo: são as mesmas 5 dos nomes. A página manda todos eles no mesmo campo de antes, e a função aceita até 15.
- A busca (`buscar_por_nomes`, em `contato/indice_de_fora.py`) junta as compras em colunas, e não linha por linha, e a segunda ida ao depósito já traz o texto das levas seguintes. Com o dobro
  de nomes, ela leva o mesmo tempo de antes. Sobre o arquivo do dia, a resposta é a mesma da versão anterior em 324 buscas com vários nomes e em 2.160 com um texto só, campo por campo.
- A mesma compra que vem por duas publicações entra uma vez só na lista.
- Nenhuma migração, tabela, variável ou recurso novo na nuvem. Mudam a função da tela e a `carga-mapa-compras-edital-de-fora`.
- Testes: `tests/test_indice_de_fora.py`, `tests/test_entrega_do_edital_de_fora.py`, `tests/test_juiz_da_base_de_leitura.py` e `tests/test_compras_para_escolher.py`.
