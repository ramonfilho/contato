## Sem tag, 23/12/2026 (branch multa-e-artigo-2026-12-23)

- `contato/decisoes_tribunais.py` (item 0.1.8): o resumo da decisão não traz mais "multa" quando a ementa diz que ela não foi aplicada, e a
  busca do artigo reconhece "artigo" e "artigos" por extenso.
- `contato/resumo_e_artigo_das_decisoes.py` corrige as 100 decisões já guardadas que mudam: 99 no resumo e 5 no artigo (4 nos dois). Só
  troca a linha que ainda tem os dez campos do rótulo de antes, e recusa decisão rotulada por modelo. Roda na função da migração.
- Nenhum banco, tabela ou migração nova. O grupo, a causa e o ranking das causas não mudam.
