## Sem tag, 23/12/2026 (branch teto-funcao-sao-paulo-2026-12-22)

- O teto da publicação (`infra/github/tetos/publicacao.json.tftpl`) passa a aceitar função `carga-mapa-*` também em São
  Paulo (sa-east-1), para o teste da leitura do diário do Tribunal de Contas de Minas, que recusa a nuvem dos Estados
  Unidos com HTTP 403. É uma linha no `NotResource` do bloco de `lambda:CreateFunction`.
- Só o administrador muda o teto. Esta PR entra depois de ele aplicar a mesma linha na conta, e antes de qualquer outra
  publicação. O plano desta pasta tem de sair sem mudança.
- O texto do teto passou de 5.826 para 5.888 caracteres sem espaço (o limite da AWS é 6.144).
