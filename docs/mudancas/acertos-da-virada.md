## Sem tag, 01/01/2027 (branch acertos-da-virada, trazido pelo tres-ajustes-do-complemento)

Um acerto para o ano que começa. Não há migração.

- **A data sugerida cai em dia útil.** Em Complete o pedido, a sugestão era o dia de hoje mais 90 dias corridos, e no pedido de 04/01/2027 saía 04/04/2027, um domingo.
  Agora ela passa para o primeiro dia útil (`dia_da_compra`, em `contato/complemento_do_pedido.py`), com o fim de semana, os feriados e os pontos facultativos de `contato/feriados_de_contagem.py`. O ano do plano e
  o da lei do orçamento seguem a mesma data. A data que a pessoa escreve não muda.

Como se prova: `tests/test_complemento_pela_tela.py` e `tests/test_endereco_e_motivo.py`.
