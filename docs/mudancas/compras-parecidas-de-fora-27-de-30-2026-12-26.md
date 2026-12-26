## Sem tag, 26/12/2026 (branch compras-parecidas-de-fora-27-de-30-2026-12-26)

- O documento da compra de outro órgão pode estar em Word e também em PDF escaneado, no mesmo edital. A leitura (`contato/entrega_do_edital_de_fora.py`) abria no máximo 2 arquivos por compra, e dois
  escaneados na frente deixavam o Word de fora. O arquivo que não dá texto deixa de gastar uma dessas 2 vagas, com até 4 arquivos abertos no total. Depois dele vem primeiro o que se diz em Word, depois
  o que não diz o formato e por fim o PDF. O tempo de cada compra continua em 40 segundos.
- O "não tem o documento" guardado antes desta mudança deixa de valer (`JEITO_DE_PROCURAR` em `contato/deposito_de_um_dia.py`).
