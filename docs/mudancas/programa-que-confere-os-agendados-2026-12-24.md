## Sem tag, 24/12/2026 (branch programa-que-confere-os-agendados-2026-12-24)

- A função nova `carga-mapa-confere-agendados` confere uma vez por dia, às 12:10, se todos os programas agendados rodaram, e manda um e-mail
  só, pelo tópico dos alarmes, com os que não rodaram e os que rodaram e falharam (Decisão 231). Sem nada a avisar, o e-mail não sai.
- `scripts/aws/lista_dos_agendados.py`: a lista dos programas sai dos arquivos do Terraform e dos fluxos do Airflow, na montagem do pacote do
  piloto. O relógio novo entra sozinho, e o que o programa não sabe ler reprova o teste com o nome dele. O batimento da captação, que nasceu fora
  do Terraform, está escrito em `carga_mapa/terraform/confere_agendados.tf`.
- `contato/agendados.py`: a regra. Vale a rodada certa da última hora devida em diante, inclusive a feita à mão. O programa de 5 minutos a 1
  hora de intervalo tem 2 horas de folga. A rodada de um relógio não encobre a falta de outro que chama o mesmo programa, e o programa novo só é
  cobrado depois da primeira hora dele.
- `contato/lambdas/confere_agendados.py`: as rodadas vêm do registro de rodada (operação `consulta.ler`, só leitura), da métrica da AWS quando
  o programa não grava rodada, e da lista de execuções quando ele é um fluxo.
- Na nuvem: uma função, o papel dela, o relógio e 2 alarmes, o de erro e o de não ter rodado. Custo de US$ 0,20 por mês. Sem migração e sem
  tabela nova. Na publicação, o alarme de não ter rodado manda 1 e-mail, porque a métrica nasce vazia.
