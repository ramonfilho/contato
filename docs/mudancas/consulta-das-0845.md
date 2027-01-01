## Sem tag, 31/12/2026 (branch consulta-das-0845)

**Duas consultas da rotina das 08:45 deixam de abrir a publicação de cada marca de produto, e devolvem as mesmas linhas.** A função do
banco cai em 15 segundos. Em 31/12/2026, às 18:52, a operação `situacao_do_orgao.orgaos_com_potencial` caiu três vezes seguidas e só
respondeu na quarta.

- O tempo estava num comando pequeno, a lista das marcas de quem assina (`_MARCAS_DE_QUEM_ASSINA`, em `contato/situacao.py`). Ela abria a
  publicação de perto de 30 mil marcas, uma a uma, numa tabela de 3,6 GB com 1 GB de memória no banco. A rotina pede 16 páginas de órgãos, e
  cada página refazia a leitura inteira.
- No registro das consultas lentas esse comando levava 4,8 s no meio das 16 páginas de 23/12, 6,6 s em 27/12 e 7,5 s em 31/12. Às 18:52 de
  31/12 a contagem de todas as tabelas rodava ao mesmo tempo, e só a contagem de `publicacao` levou 32 s. O mesmo comando levou 29,5 s.
- A fila das compras abertas (`compras_abertas.a_conferir`), da mesma rotina, tinha a mesma causa. Ela foi de 6,4 s em 23/12 para 11,2 s na manhã
  de 31/12 e 12,5 s à tarde.
- O conserto da lista: a chave do Portal começa com o CNPJ do órgão, e a tabela das marcas já tem a chave. Só a publicação em que o CNPJ não está
  no começo da chave é procurada, no índice `idx_publicacao_orgao_fora_da_chave`. A lista pode levar uma marca a mais, a do contrato que mudou
  de órgão, e o corte do órgão que já existia tira essa linha da resposta.
- O conserto da fila: cada marca é procurada no índice `idx_publicacao_compra_em_aberto`, que só tem compra não cancelada e guarda o fim do prazo.
- Os dois índices são da migração 0038. Na cópia eles ficaram com 28 MB e 14 MB e levaram 7 e 3 segundos para montar, sem travar a escrita.
- A medida foi feita num Postgres local com 4,5 milhões de publicações inventadas, as marcas de verdade e um atraso em cada leitura de disco.
  Com o banco frio, a primeira página foi de 8,8 para 3,1 s, e a fila das compras, de 17,3 para 1,7 s. Nas páginas seguintes a lista das marcas foi de
  6 s para menos de 0,6 s. Com o disco quatro vezes mais lento, a primeira página foi de 35,1 para 12,0 s.
- A consulta de antes e a de agora responderam igual a 816 pedidos na cópia, metade deles com 1.200 contratos do Portal com o CNPJ trocado ou vazio.
- `tests/test_situacao_mesma_resposta.py` e `tests/test_compra_aberta.py` comparam as consultas de antes e de agora e exigem a procura pelos índices.
  O primeiro falha com a consulta de antes, e os dois falham sem os índices.
- Falta a medida na nuvem depois de publicar: a página de 1.000 órgãos e a fila das compras, três vezes seguidas cada uma.
