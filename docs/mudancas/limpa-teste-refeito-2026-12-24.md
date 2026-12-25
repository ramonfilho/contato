## Sem tag, 24/12/2026 (branch limpa-teste-refeito-2026-12-24)

- `dado_de_teste.apagar` apaga o processo aberto por usuário de teste, com qualquer referência e com tudo o que pende dele: itens, compra escolhida,
  compra ligada e histórico. Antes só saía o de referência `TESTE-`, e o pedido de verdade nasce `PED-`.
- O processo guarda quem o abriu, na coluna nova `aberto_por`, preenchida pelo banco com o usuário da transação (migração 0051).
- O processo aberto por usuário de verdade nunca sai, nem com `TESTE-` na referência. O que usuário de verdade gravou também nunca
  sai: com usuário de verdade e de teste no mesmo processo, aberto por qualquer um dos dois, a limpeza para, não apaga nada e diz qual é o processo,
  em que tabela e o número do usuário que mexeu.
- A limpeza roda com a trava das gravações. O que alguém grava enquanto ela roda não some.
- As tabelas que pendem do processo saem do catálogo do Postgres, e tabela nova já nasce coberta.
- O depósito não guarda nada de processo: a cópia do edital de fora tem o nome da compra, vale para todos e vence em 1 dia.
- Testes: `tests/test_dado_de_teste.py`.
- A página confere o formulário antes de enviar, e a senha digitada não se perde. Na entrada e no cadastro de usuário, o e-mail segue a regra do servidor
  (`REGRA_DO_EMAIL`, igual a `PADRAO_EMAIL` por teste). No cadastro, ela confere também a secretaria que falta, as duas senhas diferentes e o nome só
  com espaço. Sem JavaScript, quem responde é o servidor, como antes. O e-mail que já está na lista de usuários
  da página também para antes de sair. A frase da recusa fica em `data-erro`, porque `data-aviso` é o recado do Exportar.
- Os testes que liam o catálogo do Postgres sem dizer o esquema, e disputavam o banco com os vizinhos, agora dizem, e
  `tests/test_catalogo_do_postgres_nos_testes.py` barra o próximo que esquecer.
- O teste das cinco cópias contava as conexões com o usuário da própria função, e a conta anterior, ainda fechando, às vezes entrava na soma. Agora
  quem conta é o dono do banco (`tests/test_conexao_da_funcao.py`).
- Testes da página: `tests/test_pedido_no_navegador.py` e `tests/test_campos_limpos.py`.
- Refeito por cima do lote 19 (0ef7c3e), no lugar do pacote 410.
