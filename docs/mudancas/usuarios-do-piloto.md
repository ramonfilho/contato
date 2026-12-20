## Sem tag, 20/12/2026 (branch usuarios-do-piloto)

- A tela do piloto de compras ganha `/usuarios`, só para o perfil central: lista os usuários da prefeitura (sem senha) e cadastra
  usuário novo (nome, e-mail, perfil, secretaria, senha inicial digitada duas vezes). O cadastro só insere, e e-mail que já existe
  volta como erro (409 na tela) sem trocar nada. As operações `acesso.usuarios` e `acesso.criar_usuario` entram na função do banco,
  e a migração 0030 (número provisório) põe a regra de acesso por linha na tabela `usuario` para o papel `compras_acesso`.
  Usuário de secretaria recebe 404 na tela e `negado` na operação. A mudança só vale depois da publicação.
