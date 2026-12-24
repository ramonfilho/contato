## Sem tag, 24/12/2026 (branch leitor-sem-repeticao-2026-12-24)

- A rodada das 05:00 dos pagamentos de 24/12/2026 falhou porque o portal da prefeitura respondeu 500 em dois meses, e a AWS rodou a mesma
  leitura mais duas vezes, até as 05:46. `carga_mapa/terraform/compras_leitor.tf`: a função `carga-mapa-compras-leitor` ganha o limite de
  repetição 0, como a cópia noturna. O leitor já tenta cada mês até 3 vezes, e a rodada do dia seguinte lê os mesmos dois meses. A rotina do
  plano anual roda em 3 dias seguidos, e o dia seguinte lê o que faltou.
- `carga_mapa/terraform/alerta.tf`: o alarme `carga-mapa-compras-leitor-com-erro` passa a olhar 4 janelas de 5 minutos, e continua ligando
  com 1 erro. A métrica de erro leva a hora do começo da chamada, e com 1 janela a AWS só olhava 15 minutos para trás. A falha das 05:15:06, de
  uma chamada das 05:00:49, não avisou ninguém. Sem a repetição, ela seria a única falha da noite.
- Os alarmes de erro do catálogo federal, da migração do banco e da conferência de prorrogação (`prorrogacao.tf`) tinham o mesmo ponto cego,
  porque essas funções também podem durar 900 s, e ganharam as mesmas 4 janelas. O da
  cópia das compras do dia também, porque o toque de 5 em 5 minutos na mesma função escondia a falha de mais de uns 4 minutos. O `tests/test_alarmes.py` agora falha quando um alarme de
  erro não alcança a duração máxima da função dele.
- `carga_mapa/terraform/programa_que_nao_rodou.tf`: só comentário. O alarme de 26 horas é avaliado uma vez por hora, e por isso volta ao
  normal até 2 horas depois da rodada.
- Na nuvem: 1 recurso criado e 5 alarmes mudados no lugar. Sem migração, sem banco ou tabela nova e sem custo novo.
