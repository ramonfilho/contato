## Sem tag, 22/12/2026 (branch normas-esfera-e-tipos-2026-12-22)

Primeiro dos três pacotes do catálogo das normas com versões por data (Decisão 104).

- A migração `0040_esfera_e_tipos_das_normas.sql` põe a coluna `esfera` (municipal, estadual ou federal) na tabela `norma_artigo`, preenchida pelo tipo nas linhas que já existem (decreto vira municipal, lei vira federal). O tipo passa a aceitar `lei_complementar` e `decreto_lei`. A chave única e o índice de uma vigente por artigo passam a incluir a esfera.
- `contato/normas_por_artigo.py`: `conferir_linha` aceita `esfera` opcional, com o decreto municipal e a lei federal quando a linha não diz, e recusa a lei complementar sem esfera. A gravação usa a chave nova. `ler_norma_com_esfera` lê "decreto estadual 48779/2024" e "lei complementar municipal 192/2015", e `ler_norma` continua devolvendo (tipo, numero, ano). A busca filtra pela esfera quando ela é dita e devolve o campo `esfera`. O nome só mostra a esfera quando ela foge da de sempre do tipo, então "Decreto 855/2023" e "Lei 14.133/2021" não mudam.
- A tabela de decisões, os acréscimos do 861/2023 e os revogados inteiros valem só na esfera de sempre de cada tipo.
- Testes em `tests/test_normas_esfera_e_tipos.py`, inclusive a migração sobre linhas que já estavam no banco e a regravação da base inteira (977 linhas do arquivo, 979 com os acréscimos) sem nenhuma linha nova nem mudada.
