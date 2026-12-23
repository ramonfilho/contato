## Sem tag, 23/12/2026 (branch entrega-do-edital-de-fora-2026-12-23)

- Função nova `carga-mapa-compras-edital-de-fora` (`contato/entrega_do_edital_de_fora.py`): recebe o objeto do pedido e devolve, na mesma
  chamada, o texto do edital de outro órgão que compra a mesma coisa, ou "nenhum". Sem banco, sem fila, sem relógio e sem endereço público.
- `compras_parecidas.buscar` devolve também a modalidade e o registro de preços de cada compra, para a regra da forma.
- A regra da forma é um parâmetro só, `contato/formas_que_servem.json`. Ela nasce sem valor e espera a revisão pedida pelo Ramon em 23/12/2026.
- Pacote novo `edital` em `scripts/aws/montar_pacote_lambda.sh`, só com o que a função usa (`scripts/aws/requisitos_edital.txt`, o pypdfium2 entre eles).
- Modo de prova: `scripts/prova_da_entrega_do_edital_de_fora.py` grava, para cada pedido, as 10 primeiras, a escolha e o texto devolvido.
