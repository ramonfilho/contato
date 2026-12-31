## Sem tag, 31/12/2026 (branch prorrogacao-rapida)

**A fila da conferência de prorrogação deixa de abrir a linha de cada contrato na tabela, e devolve as mesmas linhas.** A operação
`prorrogacoes.a_conferir` levava de 13 a 17 segundos, e a função do banco cai em 15. Em 31/12/2026 a rotina
`carga-mapa-conferencia-prorrogacao` falhou nas quatro tentativas.

- O tempo é de leitura de disco. A consulta procura um a um perto de 22 mil contratos e abria a linha de cada um numa tabela de 3,6 GB, com
  1 GB de memória no banco. Nos minutos das consultas de 31/12/2026 a nuvem leu perto de 22 mil páginas soltas por consulta, a 0,6 ms cada, com
  o processador entre 5% e 15%. Repetir não ajudava, porque as páginas não cabem na memória.
- A linha com os órgãos do cliente (28/12/2026) não é a causa principal. No registro das consultas lentas a consulta de antes já levava de 13,3 a
  14,9 s em quase todas as rodadas de 27/12 e 28/12. A união com os órgãos do cliente somou perto de 10% de leituras e empurrou a consulta
  para cima dos 15 s.
- A medida foi repetida num Postgres local com 4,5 milhões de contratos inventados e as chaves de verdade dos contratos com produto. O caminho é
  o mesmo, um contrato por vez, e a consulta leu de 28 mil a 30 mil páginas do disco.
- O conserto tem duas partes, e nenhuma basta sozinha. O texto da consulta procura cada contrato em ordem de chave, e a migração 0037 cria o índice
  `idx_publicacao_fila_da_prorrogacao`, com todas as colunas que ela lê. Só com o texto foram de 27 mil a 29 mil páginas. Só com o índice, de
  26 mil a 30 mil. Com os dois, de 8 mil a 10 mil. Pela mesma conta, a consulta fica perto de 5 segundos na nuvem.
- O índice ficou com 233 MB na cópia e levou menos de 30 segundos para montar. Ele é criado sem travar a escrita. O banco da nuvem tem 9,4 GB livres.
- A consulta de antes e a de agora responderam igual a 144 pedidos na cópia, e a lista inteira de candidatos também saiu igual (7.306 contratos).
- `tests/test_prorrogacao.py` compara as duas consultas numa base sorteada, exige que a procura seja só pelo índice (com a consulta de antes esse
  teste falha) e faz a ida e a volta da migração.
- Falta a medida na nuvem depois de publicar: a mesma operação, três vezes seguidas.
