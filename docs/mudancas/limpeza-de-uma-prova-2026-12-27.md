## Sem tag, 27/12/2026 (branch limpeza-de-uma-prova-2026-12-27)

A limpeza do dado de teste pode tirar só os usuários de uma prova, e nenhuma limpeza leva a nomeação de gente de verdade (migração 0065). Em 27/12/2026 a medida de carga criou 715 usuários, e a limpeza levou junto o
acesso de teste que o Ramon tinha criado no roteiro.

- A operação `dado_de_teste.apagar` aceita `prova`, o começo do e-mail dos usuários dela. O nome vale inteiro: `carga-1` não leva `carga-10`. Sem o campo, ela continua como era.
- A nomeação de quem aprova não sai mais junto com quem nomeou. Ela fica, sem o nome de quem nomeou, e só sai com quem foi nomeado.

A migração é a última da ordem: da 0058 à 0064 são de outros rascunhos, que entram antes. Para voltar atrás, basta publicar a versão anterior.
