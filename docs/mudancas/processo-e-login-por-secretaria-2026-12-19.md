## Sem tag, 19/12/2026 (branch processo-e-login-por-secretaria-2026-12-19)

**O banco do piloto de compras guarda o processo de cada compra, do pedido da secretaria até a assinatura, e a prova de que uma
secretaria não lê nem altera o processo de outra entra na suíte.** São os itens 0.5 e 0.4 do fluxo da compra.

- `contato/migracoes_compras/0014_processo_da_compra.sql` (nova): `etapa_do_processo` (as 11 etapas), `movimento_do_processo` (avanço,
  devolução com motivo e assinatura) e `compra_publicada_do_processo`, com a regra de acesso por linha do processo. A tabela `processo` não muda.
- `contato/processo_da_compra.py` (novo): abrir, avançar, devolver, assinar, ligar a compra publicada e ler.
- `contato/acesso_do_piloto.py`: `acao_do_usuario`, a escrita em nome de um usuário, e a etapa de cada processo em `processos`.
- `contato/lambdas/compras_banco.py`: as seis operações `processo.*`.
- `tests/test_processo_da_compra.py` e `tests/test_login_por_secretaria.py` (novos).

**O que não muda:** a tela, a busca, o login, o Terraform e os dados que já estão no banco. A migração 0014 sai junto com o código, porque
`acesso.processos` passa a ler a etapa.
