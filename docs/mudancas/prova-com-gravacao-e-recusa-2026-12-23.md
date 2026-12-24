## Sem tag, 23/12/2026 (branch prova-com-gravacao-e-recusa-2026-12-23)

- O disparo à mão ganha a caixa `prova_com_gravacao`: as decisões do campo `prova_do_par` viram decisões de teste (chave `TESTE-`), passam pela
  regra, pelo par e pela gravação com o código da noite, são lidas de volta e apagadas no fim, também quando algo falha no meio.
- Migração 0047: a função `apagar_decisao_de_teste`, que só alcança a chave `TESTE-`. Nenhuma tabela nasce nem muda.
- `decisoes.buscar`, `decisoes.estado` e `decisoes.chaves` deixam de fora a decisão de teste. Operações novas: `decisoes_de_teste.ler` e
  `decisoes_de_teste.apagar`.
- A caixa `simula_recusa_do_tribunal` roda o leitor do diário do TCE-MG com um diário de mentira (HTTP 403 e depois sem resposta) e sai com o
  código 3, que faz o alarme mandar o e-mail. Nada vai ao site.
- O leitor do diário trata como recusa a página "The requested URL was rejected". Antes ela valia como uma busca sem edição, sem aviso.
