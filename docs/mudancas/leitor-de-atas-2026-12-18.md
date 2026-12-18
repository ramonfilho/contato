## Sem tag, 18/12/2026 (branch leitor-de-atas-2026-12-18)

Item 9 do piloto de compras, leitor das atas de registro de preços. Parte do ramo do PR 177.

**Para que serve.** O PR 177 criou o estado "ata assinada", mas a tabela `ata_do_cliente` está vazia. Este pacote lê as atas de Contagem no portal federal e enche a tabela.

**O que muda.**
- `contato/fontes/atas_pncp.py`: lê `/v1/atas` de um CNPJ, por vigência, 50 por página, 3 s entre pedidos (o cliente do `carga_mapa`), e confere o total do portal.
- `contato/atas_do_cliente.py`: valida e grava pela função do banco, só o que mudou, sem DELETE.
- `contato/compras_leitor.py`: `ler_atas`, a operação `atas.ler` e o passo `atas` da rodada da noite, depois das compras. Ata incompleta segura a ligação da noite.
- `contato/lambdas/compras_banco.py`: operações `atas_do_cliente.gravar` e `atas_do_cliente.contar`.
- Migração 0012: o passo `atas` entra na marca da rodada da noite.

**Limites.** Os testes usam respostas montadas pelo esquema do swagger, porque nenhum agente pode chamar o portal. O tamanho máximo de página de atas não foi medido. A tabela não guarda vigência.

**Como provar.** `tests/test_leitor_de_atas.py` (13 testes, sem rede).
