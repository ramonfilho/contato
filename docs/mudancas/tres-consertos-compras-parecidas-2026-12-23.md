## Sem tag, 23/12/2026 (branch tres-consertos-compras-parecidas-2026-12-23)

- A página `/compras-parecidas` reconhece a compra da mesma secretaria. `candidatas` lia o cadastro de secretarias sem dizer ao banco quem lê,
  e a regra de acesso por linha devolvia zero linhas. A leitura agora se diz da carga, numa transação só de leitura, e fica na prefeitura do
  usuário. Os testes rodavam como dono das tabelas, que não passa pela regra. O teste novo usa o papel da nuvem.
- O texto que o servidor digitou sai na escolha (`texto_buscado`), nas operações `compras_para_escolher.pedido` e `.modelo`, e a página usa
  esse texto em "Trocar" no lugar do título do processo.
- A espera pelo vetor de sentido do pedido cai de 8 s para 1 s. Sem o vetor, a busca segue só pelas palavras, como antes. Vale também para
  `base_de_leitura.buscar`, que usa a mesma espera. O lote de pedidos da prova à mão (`scripts/prova_da_busca_por_sentido.py`) espera 100 s,
  porque 64 textos não cabem em 1 s.
- Nenhum banco, tabela ou migração nova: a coluna `texto_buscado` já existe (migração 0044), e a permissão de leitura também (migração 0008).
- Testes: `tests/test_compras_para_escolher.py` e `tests/test_vetor_de_sentido.py`.
