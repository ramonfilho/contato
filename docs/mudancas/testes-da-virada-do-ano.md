## Sem tag, 01/01/2027 (branch testes-da-virada-do-ano)

- **Três testes deixam de depender do dia em que rodam.** Nada do produto muda.
  - A compra da carga recusada uma vez (`tests/test_documentos_da_compra.py`) roda com a data de 30/12/2026. De 1 a 4 de janeiro a carga das compras antigas para de propósito, e o teste caía nesses dias.
  - Dois testes do pedido sem internet (`tests/test_pacote_no_navegador.py`) esperavam o número do pedido com o ano de 2026, e agora aceitam o ano do dia.
- **Um teste novo protege a pausa de 1 a 4 de janeiro** com o banco de verdade: nos quatro dias nada é pedido ao portal, e no dia 5 a compra volta.
