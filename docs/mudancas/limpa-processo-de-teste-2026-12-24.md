## Sem tag, 24/12/2026 (branch limpa-processo-de-teste-2026-12-24)

- `dado_de_teste.apagar` apaga o processo aberto por usuário de teste, com qualquer referência e com tudo o que pende dele: itens, compra escolhida,
  compra ligada e histórico. Antes só saía o de referência `TESTE-`, e o pedido de verdade nasce `PED-`.
- O processo guarda quem o abriu, na coluna nova `aberto_por`, preenchida pelo banco com o usuário da transação (migração 0051).
- O processo aberto por usuário de verdade nunca sai, nem com `TESTE-` na referência. Se um usuário de teste mexeu nele, a limpeza para, não apaga nada
  e diz qual é o processo e em que tabela.
- As tabelas que pendem do processo saem do catálogo do Postgres, e tabela nova já nasce coberta.
- O depósito não guarda nada de processo: a cópia do edital de fora tem o nome da compra, vale para todos e vence em 1 dia.
- Testes: `tests/test_dado_de_teste.py`.
- A página confere o e-mail antes de enviar, na entrada e no cadastro de usuário, pela regra do servidor (`REGRA_DO_EMAIL`, igual a `PADRAO_EMAIL` por
  teste). Quem esquece o @ lê o aviso no campo, e a senha continua digitada. Sem JavaScript, quem responde é o servidor, como antes.
- O teste do pedido que lia os índices de todos os esquemas lê só os da tabela dele, e a disputa com outro teste acaba. Outros três testes que
  liam o catálogo sem dizer o esquema agora dizem.
- Testes da página: `tests/test_pedido_no_navegador.py` e `tests/test_campos_limpos.py`.
