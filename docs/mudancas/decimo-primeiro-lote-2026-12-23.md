## Sem tag, 23/12/2026 (branch decimo-primeiro-lote-2026-12-23)

- O porteiro da publicação (`scripts/porteiro_leitores.py`) deixa de contar como leitor o relógio `carga-mapa-compras-toque-edital-de-fora`, de 5 em
  5 minutos (Decisão 208).
- Por quê: ele nasceu no #314 fora da lista `RELOGIOS_DE_TOQUE`. O trecho protegido da PR que muda o banco e a imagem das fontes vai de 60 a 350 s
  depois do merge, mais comprido que os 5 minutos do ritmo dele, então toda espera acabava no teto e o merge não saía. A conta do porteiro, repetida de
  20 em 20 s até as 00:25 de 24/12, não achou nenhum instante livre com ele, e achou brechas sem ele.
- Por que ele não é leitor: o toque só lê o arquivo da busca no depósito e responde (`handler` em `contato/entrega_do_edital_de_fora.py`). Ele não abre
  banco, não chama o Portal e não grava.
- Testes em `tests/test_porteiro_leitores.py`: a lista fechada com os quatro nomes, o relógio que trancava a publicação, e o toque que só faz leitura no
  depósito. Os dois primeiros falham sem a mudança.
