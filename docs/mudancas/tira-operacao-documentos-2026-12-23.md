## Sem tag, 23/12/2026 (branch tira-operacao-documentos-2026-12-23)

- A função dos leitores (`carga-mapa-compras-leitor`) perde a operação `compras.documentos`, que lia os arquivos das compras (item 0.1.15).
  Quem lê esses arquivos é o leitor único das 00:30 (`contato/leitor_da_noite.py`), que já estava no ar. O relógio das 05:30 já tinha saído.
- `contato/compras_leitor.py`: o evento `compras.documentos` passa a ser recusado antes de chegar ao banco e ao portal, com a lista das
  operações que existem. Os pagamentos (`pagamentos.ler`), os planos (`plano.*`) e a leitura das compras (`compras.ler`) não mudam.
- `contato/documentos_da_compra_leitor.py` fica, porque o leitor das 00:30, a leitura de imagem e a entrega do edital de fora usam as
  peças dele. A `ler_documentos`, que lia um lote inteiro, não tem mais quem a chame no ar e serve aos testes da leitura.
- Sem migração e sem mudança na nuvem além do código da função. Teste em `tests/test_documentos_da_compra.py`.
