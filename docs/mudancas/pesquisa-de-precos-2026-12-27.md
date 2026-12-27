## Sem tag, 27/12/2026 (branch pesquisa-de-precos-2026-12-27)

- A pesquisa de preços do sistema de compras (migração 0058 do banco do piloto): `precos.ler` procura sozinho o preço de cada item do pedido nas compras públicas
  já concluídas de Minas, diz quais valem e o motivo dos que não valem, e guarda o que achou. `precos.anotar` grava o que a pessoa muda, e `precos.anexo` devolve o
  arquivo da resposta da empresa. O valor do item é o preço do meio.
- Sem três preços do último ano entram as compras mais antigas, corrigidas pelo IPCA do IBGE, com a conta guardada e a justificativa já escrita.
- A compra só sai da etapa de preços quando cada item tem três preços ou uma justificativa.
- A base sai dos pacotes do Tribunal de Contas de Minas (`contato/precos_do_tribunal.py`) e entra em lotes (`base_de_precos.gravar`). Ela ainda não foi mandada para o banco do ar.
