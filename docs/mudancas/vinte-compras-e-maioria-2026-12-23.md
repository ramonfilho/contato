## Sem tag, 23/12/2026 (branch vinte-compras-e-maioria-2026-12-23)

- Na página `/compras-parecidas`, o modelo que escolhe lê 20 compras de Contagem em vez de 10 (Decisão 188), e as formas que não servem para a
  compra nova saem antes de a lista ser montada. A operação `compras_para_escolher.candidatas` ganha o campo opcional `forma`.
- O modelo responde "a mesma coisa", "parecida" ou "nenhuma" (Decisão 191). A parecida vem primeiro na lista, sem vir selecionada, e só ela traz o aviso
  "Não encontramos uma compra igual em Contagem. As mais próximas estão abaixo." (Decisão 179, pacote 328, que entrou neste ramo).
- O modelo é perguntado 3 vezes ao mesmo tempo, e vale a maioria (Decisão 182, `julgar_por_maioria`). A página segue quando 2 dizem o mesmo. Uma
  resposta de cada (igual, parecida e nenhuma) vale parecida, porque duas das três viram algo próximo.
- A medida de cada busca, no registro da função da tela, ganha `candidatas` e `votos`. `tiradas_pela_forma` sai da operação direta.
- A busca do redator (`base_de_leitura.buscar`) e a de outros órgãos seguem com 10 candidatas e uma resposta.
- Nenhum banco, tabela, migração ou recurso novo na nuvem.
- Só vai ao ar depois de prova cega nova, porque as três mudam a busca.
- Testes: `tests/test_compras_para_escolher.py` e `tests/test_juiz_da_base_de_leitura.py`.
