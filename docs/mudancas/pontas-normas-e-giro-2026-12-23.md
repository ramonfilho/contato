## Sem tag, 23/12/2026 (branch pontas-normas-e-giro-2026-12-23)

- A lista das normas citadas e não guardadas (`normas.estado`) deixa de mostrar a norma que já está no catálogo. O filtro olhava só o dia
  da varredura, e com duas varreduras em 23/12/2026 os 4 decretos guardados entre elas continuavam na lista (45 em vez de 41).
- Nenhum banco, tabela ou migração nova. Teste em `tests/test_versoes_e_citadas_das_normas.py`.
