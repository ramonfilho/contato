## Sem tag, 23/12/2026 (branch toque-aquece-o-sentido-2026-12-23)

- O toque de 5 em 5 minutos da função `carga-mapa-compras-sentido` passa a ler o arquivo dos pesos do modelo inteiro (1,06 GB), uma vez por
  container (`aquecer`, em `carga_mapa/sentido/sentido.py`). Antes ele só conferia que o modelo estava mapeado, e cada palavra nova do pedido
  esperava o disco da imagem.
- A leitura usa 16 leituras ao mesmo tempo, para aos 60 s e continua no toque seguinte. O pedido do servidor não espera essa leitura.
- O resultado da busca não muda: os vetores são os mesmos. Nenhum banco, tabela, migração ou recurso novo na nuvem.
- A imagem da função é montada de novo na publicação, porque a pasta `carga_mapa/sentido` mudou.
- Testes: `tests/test_sentido_da_imagem.py`.
