## Sem tag, 22/12/2026 (branch decretos-citados-de-contagem-2026-12-22)

- A base dos decretos de Contagem (`contato/dados/base_dos_decretos`) ganha 12 dos 13 decretos citados pelos decretos guardados e que
  estavam fora dela (Decisão 108): 424/2014, 11.172/2003, 1.478/2010, 1.573/2011, 1.838/2012, 1.870/2012, 200/2013, 730/2018,
  1.060/2019, 1.160/2019, 1.519/2025 e 1.817/2026, com 269 registros por artigo a mais no `normas_por_artigo.jsonl` (977 no total, os
  708 de antes iguais). O id de cada página saiu do filtro público da lista do portal, e o texto foi baixado e gravado pelas mesmas
  funções da varredura (`contato/normas_atualizacao.md_da_norma`). O 1.719/2020 ficou de fora: a página dele no portal (id 21100)
  respondeu HTTP 500 três vezes.
- `contato/atualizacao_da_noite.py`: nas noites com estado no S3, o decreto que a semente tem e o estado não tem é copiado para o estado
  (`semeia_o_que_falta`, campo `semente_nova` do relatório), e a varredura seguinte o corta e grava pela operação `normas.gravar`. Nada
  que o estado já tem é sobrescrito.
- `contato/normas_por_artigo.py`: os 4 citados revogados inteiros (11.172/2003, 1.478/2010, 1.573/2011 e 1.160/2019) entram em
  `REVOGADOS_INTEIROS`, com o artigo da norma que revoga, lido na base. O decreto revogado inteiro fica revogado em todas as versões,
  inclusive o artigo repetido no arquivo (o art. 2º do 1.478/2010 deixava de ser "a conferir").
- Testes em `tests/test_decretos_citados_de_contagem.py`, e a contagem da semente em `tests/test_atualizacao_da_noite.py` (47 arquivos).
