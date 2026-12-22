## Sem tag, 22/12/2026 (branch leis-municipais-de-contagem-2026-12-22)

- A base das normas de Contagem (`contato/dados/base_dos_decretos/decretos_contagem/`) ganha as 5 leis municipais citadas pelos
  decretos guardados (Decisão 107): as Leis 4.747/2015 e 4.972/2018 e as Leis Complementares 8/2005, 192/2015 e 247/2017, com 197
  registros por artigo a mais no `normas_por_artigo.jsonl` (1.174 no total, os 977 de antes iguais e na mesma ordem). O id de cada
  página saiu do filtro público da lista do portal, e o texto foi gravado pelas mesmas funções da varredura.
- `contato/normas_corte.py`: os arquivos `lei_N_ANO.md` e `lei_complementar_N_ANO.md` entram no corte depois dos decretos, com esfera
  `municipal` em cada registro. "Revogada pela" nas Observações também marca a norma inteira. O capítulo reeditado, o mesmo capítulo do
  mesmo título que volta e recomeça no primeiro artigo dele, vira nova versão dos artigos, com a exceção `capitulo_reeditado`.
- `contato/normas_por_artigo.py`: a tabela `DECISOES_DAS_LEIS_MUNICIPAIS` (o Capítulo IV da Lei Complementar 192/2015 substituído pela
  318/2022 e o art. 24 revogado por ela) e `LEIS_MUNICIPAIS_REVOGADAS_INTEIRAS` (a 247/2017, revogada pelo art. 76 da 380/2025). As
  duas valem só na esfera municipal.
- `contato/normas_atualizacao.py` e `contato/atualizacao_da_noite.py`: a varredura relê as leis junto com os decretos, a lei municipal
  citada conta como guardada, o nome do registro separa a lei municipal da federal de mesmo número, e a noite copia da semente a lei que
  o estado não tem.
- Testes em `tests/test_leis_municipais_de_contagem.py`, e a contagem da base em `tests/test_normas_esfera_e_tipos.py`.
