## Sem tag, 18/12/2026 (branch leitor-de-atas-2026-12-18)

Item 9 do piloto de compras, leitor das atas de registro de preços. Parte do ramo do PR 177.

**Para que serve.** O PR 177 criou o estado "ata assinada", mas a tabela `ata_do_cliente` está vazia. Este pacote lê as atas de Contagem no portal federal e enche a tabela.

**O que muda.**
- `contato/fontes/atas_pncp.py`: lê `/v1/atas` de um CNPJ, por vigência, 500 por página (medido: 402 atas numa página só), 3 s entre pedidos (o cliente do `carga_mapa`), e confere o total do portal.
- `contato/atas_do_cliente.py`: valida e grava pela função do banco, só o que mudou, sem DELETE.
- `contato/compras_leitor.py`: `ler_atas`, a operação `atas.ler` e o passo `atas` da rodada da noite, depois das compras. Ata incompleta segura a ligação da noite.
- `contato/lambdas/compras_banco.py`: operações `atas_do_cliente.gravar` e `atas_do_cliente.contar`.
- Migração 0012: o passo `atas` entra na marca da rodada da noite.

**Dados reais (18/12/2026, Mac, 3 s entre pedidos, autorizado pelo Ramon às 17:22).** O portal devolveu 402 atas, todas da Prefeitura (os outros 24 CNPJs responderam 204). Nenhuma cancelada, nenhuma subrogada. 85 das 402 apontam para compras que o banco já leu, e 273 são de compras de 2025. O leitor funcionou sem mudança de lógica. Mudou só o tamanho da página, de 50 para 500, e a função aceita o tamanho como parâmetro.

**Limites.** A tabela não guarda vigência. As atas de compras de 2025 só ligam quando as compras de 2025 forem lidas.

**Como provar.** `tests/test_leitor_de_atas.py` (16 testes, sem rede, com a resposta gravada do portal).
