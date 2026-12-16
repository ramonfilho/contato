## Sem tag, 16/12/2026 (branch situacao-do-orgao-consulta-lenta-2026-12-16)

**A consulta da situação de um órgão e um produto deixa de abrir a publicação de todas as marcas do país, e a resposta
continua a mesma.** Em 16/12/2026 a operação `situacao_do_orgao.consultar` levou 14,6 s, 13,6 s e 14,2 s na nuvem, e a
função do banco cai com 15 s por chamada.

- O tempo era de disco. Nos minutos das três consultas o banco da nuvem usou de 4% a 9% do processador e leu perto de 67
  mil páginas do disco, umas 22 mil por consulta, a 0,6 ms cada uma.
- A medida foi repetida num Postgres local com dados inventados na escala da base (2,9 milhões de publicações e 20 mil
  marcas de produto), com a memória de 88 MB e as estatísticas do planejador da nuvem. A mesma consulta leu 31 mil
  páginas do disco em toda repetição.
- As páginas vinham do comando que busca os contratos do órgão. O banco não tinha como saber que o órgão tem poucas
  marcas, abria a publicação de 18 mil marcas do país, uma a uma, e ficava com as 3 do órgão. A junção das cópias de
  outras fontes, que era a suspeita, custou centésimos de milissegundo por contrato.
- O conserto mora na função `_cortes` de `contato/situacao.py`. Quando o pedido diz o órgão ou a cidade, ela roda antes
  dois comandos pequenos: quem assina por esse órgão (ele mesmo e, na prefeitura, também o fundo e a secretaria da
  cidade) e as marcas das publicações de quem assina, só dos produtos vendidos ao tipo do órgão. A lista dessas marcas
  entra no corte dos comandos grandes. A lista alvo (`situacao_do_orgao.orgaos_com_potencial`) usa o mesmo comando e
  ganha o mesmo corte.
- As páginas lidas do disco no banco local, com a memória vazia, antes e depois: a Câmara com um produto foi de 33.179
  para 648, e da segunda vez em diante de 31 mil para nenhuma (de 141 ms para 13 ms). A prefeitura com mais publicações
  da base, com 231 órgãos que assinam por ela, foi de 44.915 para 8.174. Um órgão só na lista alvo foi de 28.605 para
  666, e a página de 1.000 órgãos, que é a da rodada das 08:45, de 41.092 para 17.911. Com as estatísticas do banco
  refeitas do zero, o código novo leu o mesmo número de páginas, e o de antes chegou a 288 mil na mesma prefeitura.
- O código da main e o deste ramo responderam os mesmos 1.330 pedidos no banco local, e os dois arquivos de resposta
  saíram idênticos. São 24.143 linhas de órgão e produto: 442 com cópia em outra fonte, 64 com contrato sem data de fim,
  386 com contrato assinado por secretaria ou fundo e 21.995 sem contrato nenhum.
- `tests/test_situacao_mesma_resposta.py` faz cada pedido com os cortes de antes e com os de agora e exige a mesma
  resposta. Outro teste do arquivo confere que todo comando grande de um pedido com órgão leva a lista das marcas.
- Não há migração, índice novo nem permissão nova. O pedido do mapa inteiro, sem órgão nem cidade, e as operações
  `situacao_do_orgao.contar` e `situacao_do_orgao.contratos_por_fonte` continuam lendo todas as marcas, no tempo de antes.
- Falta a medida na nuvem, depois do deploy: a mesma consulta, no mesmo órgão e no mesmo produto, três vezes.
