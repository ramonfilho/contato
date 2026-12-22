## Sem tag, 21/12/2026 (branch frequencias-da-busca)

- A busca de compra parecida volta a ler a raridade das palavras comuns da estatística do índice da 0028 quando roda com o
  usuário restrito. A migração 0031 (renumerada de 0030 na publicação) cria a função `palavras_comuns_do_objeto()`, que lê a `pg_stats` com os direitos do
  dono (SECURITY DEFINER, search_path preso no esquema), e `_frequencias`, em `contato/compra_parecida_na_captacao.py`,
  passa a ler por ela. A `pg_stats` só mostra estatística de índice a quem é dono dele, e no ar a busca roda com o usuário
  restrito: ele lia zero linhas, contava cada palavra do pedido pela `publicacao` inteira e caía no teto de 8 s. Medido no
  ar em 21/12/2026, com a 0029 pronta e as duas tabelas com estatística: "limpeza de piscina" caiu em 8,7 a 9,5 s nas 3
  tentativas, e só a contagem de "limpez" pela `publicacao` passou de 10 s. Nos testes a busca rodava com o dono, e a
  estatística aparecia. O teste novo cria um papel sem ser dono, confere que a leitura direta não acha nada e que a função
  dá a mesma raridade, sem nenhuma contagem. A volta da 0031 fica em `contato/migrations/volta/`.
- Os testes do preenchimento da 0029 tiram a 0031 e a 0030 pelas voltas antes de refazer a 0029, e esperam as versões 29, 30 e 31.
