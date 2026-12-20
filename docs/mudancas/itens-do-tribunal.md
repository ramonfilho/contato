## Sem tag, 20/12/2026 (branch itens-do-tribunal)

- A carga do Tribunal de Contas de Minas passa a ler o `itemContrato.csv` de cada cidade e a gravar, por contrato, o item, a
  quantidade, a unidade e o preço unitário (`vlr_item`) na tabela nova `item_do_contrato_do_tribunal` (migração 0031, com o
  caminho de volta em `contato/migrations/volta/`). O índice de palavras da descrição nasce junto da tabela vazia, sem depender de
  função criada por outra migração. Duas operações novas na função do banco, `itens_do_contrato_do_tribunal.gravar` e `.contar`.
- `carregar` ganha `so_itens` (só os itens, sem regravar contrato, termo nem progresso) e, na linha de comando, `--so-itens` e
  `--so-o-que-mudou`. Com `so_o_que_mudou`, só vão os itens novos e os diferentes. O comando `itens` conta os itens de uma
  cidade e em quantos contratos a soma de quantidade vezes preço fica a 1% do valor do contrato.
- `ler_cidades` devolve também os itens da cidade (sexto elemento), e `CSVS_DA_CARGA` passa a ter o `itemContrato`.
- Nada foi publicado, migrado nem carregado na nuvem. A numeração 0031 supõe que a 0028, a 0029 e a 0030 já estejam na main:
  até lá o teste de numeração da CI acusa salto.
