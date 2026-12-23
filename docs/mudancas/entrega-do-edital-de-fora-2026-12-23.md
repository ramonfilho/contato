## Sem tag, 23/12/2026 (branch entrega-do-edital-de-fora-2026-12-23)

- Função nova `carga-mapa-compras-edital-de-fora` (`contato/entrega_do_edital_de_fora.py`): `edital_de_fora.sugerir` devolve
  até 3 compras de outros órgãos de uma busca só (a do juiz na frente, ou nenhuma), e `edital_de_fora.texto` devolve o texto do edital da
  compra escolhida pelo servidor. Sem banco, sem fila, sem relógio e sem endereço público.
- `compras_parecidas.buscar` devolve também a modalidade e o registro de preços de cada compra, para a regra da forma.
- A regra da forma é um parâmetro só, `contato/formas_que_servem.json`. No edital, pregão, registro de preços e
  concorrência servem entre si, e a dispensa e o credenciamento ficam cada um à parte (Decisões 143 e 144, 23/12/2026).
- Pacote novo `edital` em `scripts/aws/montar_pacote_lambda.sh`, só com o que a função usa (`scripts/aws/requisitos_edital.txt`, o pypdfium2 entre eles).
- Modo de prova: `scripts/prova_da_entrega_do_edital_de_fora.py` grava, para cada pedido, as 10 primeiras, a ordem das 3 e o texto devolvido.
