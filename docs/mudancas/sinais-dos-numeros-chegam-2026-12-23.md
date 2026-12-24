## Sem tag, 23/12/2026 (branch sinais-dos-numeros-chegam-2026-12-23)

- Todo número em dúvida guardado passa a chegar à base de leitura do redator. Antes só chegava o da página que vira trecho, e a base só faz
  trecho de parte segura do tipo pedido: na prova no ar de 23/12/2026 foram 261 de 841. Os outros saem agora em
  `numeros_em_duvida_fora_dos_trechos`, por página, com o tipo e a separação da parte. O texto da parte duvidosa continua fora da base.
- A busca da tela devolve cada número com o pedaço de texto em volta dele, que antes ela descartava, e os números das outras páginas do
  documento em `numeros_em_duvida_fora_do_trecho`. A tela não mostra nada novo.
- O trecho do número que está no texto guardado é montado na leitura, pela posição que a conferência já tem. Não há migração, nada é regravado
  no banco e nenhuma página é relida (Decisão 186).
- Medido no Postgres de teste com os 841 números da prova: o código de antes devolve 261 na base e o novo devolve 841, todos com trecho. A
  maior resposta da base foi de 166 KB para 177 KB. A da busca da tela foi de 24 KB para 111 KB no termo "contrato".
- A lista fora dos trechos para em 3.000 números por resposta, e `total` diz quantos são.
- O CPF não sai nas duas saídas. Ele vira bolinhas no trecho antes do corte, e a leitura que é um CPF, ou parte de um, some junto com a outra.
  O trecho da segunda leitura já está cortado no banco: nele, os algarismos encostados no começo e no fim também viram bolinhas.
