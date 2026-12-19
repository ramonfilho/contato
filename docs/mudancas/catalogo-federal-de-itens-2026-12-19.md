## Sem tag, 19/12/2026 (branch catalogo-federal-de-itens-2026-12-19)

**O catálogo federal de materiais e de serviços entra no banco do piloto de compras, com busca.** Item 0.1.1 do passo 0 do estudo do setor de compras. Critério do Ramon, 19/12/2026 às 09:53:56: "começar pela lista do governo federal e manter como pendência na implementação do teste os códigos do Sigma". Nada foi aplicado nem gravado na nuvem.

- Migração `0016_catalogo_federal_de_itens.sql` (número por ordem de quem coordena, com a 0013, a 0014 e a 0015 reservadas a outras PRs): `item_do_catalogo_federal` e `carga_do_catalogo_federal`.
- Código: `contato/catalogo_federal.py` (carga que repete sem duplicar, busca por código e por palavras).
- Prova: `tests/test_catalogo_federal.py`, e a medida com os arquivos reais está na descrição da PR.
