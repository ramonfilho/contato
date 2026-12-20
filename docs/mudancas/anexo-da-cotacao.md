## Sem tag, 20/12/2026 (branch anexo-da-cotacao)

**O servidor anexa ao processo de uma compra o arquivo de uma cotação recebida de fornecedor, com a data da cotação.** É o pacote
anexo-da-cotacao do item 4.4 da pesquisa de preços (desenho de 20/12/2026 no cartão Pesquisa de preços). Usa só o que já está no ar: o
processo de cada compra e o login por secretaria.

- `contato/anexo_da_cotacao.py` (novo): rotas `/anexos` da tela. O envio exige o token da sessão (403 sem gravar), o arquivo tem limite de 4 MB e
  só pdf, png, jpg, docx e xlsx (conferidos pelo nome e pelos primeiros bytes), e o banco confirma que o usuário vê o processo antes de o arquivo ir
  ao S3. A leitura confere o SHA-256, e o arquivo volta igual ao enviado ou não volta.
- `contato/anexo_da_cotacao_no_banco.py` (novo) e `contato/lambdas/compras_banco.py`: operações `anexo_da_cotacao.autorizar`, `registrar`, `listar` e `ler`.
- `contato/migracoes_compras/0037_anexo_da_cotacao.sql` (número provisório): tabela `anexo_da_cotacao` com acesso por linha igual ao do processo, sem alteração nem exclusão.
- `contato/tela_do_piloto.py`: quatro linhas que entregam a rota `/anexos` ao módulo novo.
- `carga_mapa/terraform/compras_tela.tf`: a tela ganha leitura, gravação e exclusão só na pasta `anexos-da-cotacao/` do bucket de dados, e a variável do bucket.
- Testes em `tests/test_anexo_da_cotacao.py`, com um S3 de mentira em memória. Nada foi gravado no ar.
