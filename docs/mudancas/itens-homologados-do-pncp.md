## Sem tag, 20/12/2026 (branch itens-homologados-do-pncp)

- Nova tabela `item_homologado_do_pncp` (migração 0032, com o caminho de volta em `contato/migrations/volta/`): o preço unitário homologado de cada item do Portal Nacional de Contratações Públicas, com quantidade, unidade de medida, código do catálogo federal, fornecedor (só empresa), órgão, UF e dia. Item 4.1.1 do cartão da pesquisa de preços, pacote `itens-homologados-do-pncp`.
- Novo leitor `contato/itens_homologados_do_pncp.py`: lê os resultados por dia na API de dados abertos do governo federal e, numa segunda leitura limitada por rodada, os itens de cada compra para a descrição, a unidade e o código do catálogo. Reusa o cliente de `carga_mapa/pncp.py` com uma tentativa por pedido: uma consulta por vez, 3 segundos entre elas e parada no primeiro HTTP 429.
- `carga_mapa/permissoes.py` põe a tabela nova na lista que o usuário restrito da nuvem escreve. Os testes de ida e volta das migrações antigas desfazem a 0032 depois do `migrar`, para comparar as tabelas como antes.
- Numeração: a 0028 a 0031 estão em PRs abertos, então a CI acusa o salto até elas entrarem na main. A fila renumera no merge.
