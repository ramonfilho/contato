## Sem tag, 24/12/2026 (branch alarmes-banco-compras-2026-12-24)

- O banco do piloto de compras (`compras-piloto`) ganha cinco alarmes em `carga_mapa/terraform/banco_compras_alarmes.tf`. Até aqui só o banco da
  captação tinha alarme de CPU, conexões, crédito de CPU e memória.
- Os limites saem de 1.850 períodos de 5 minutos deste banco, de 18 a 24/12/2026: CPU média de 30% ou mais em 3 de 4 períodos, 9 conexões ou mais
  em 2 de 3 (o teto do usuário das funções é 10), saldo de crédito abaixo de 200 e memória livre abaixo de 65 MB por 5 minutos.
- Avisam pelo tópico `carga-mapa-alerta`, como os outros. Custo: US$ 0,60 por mês, com o do disco da captação.
- Os dois bancos ganham o alarme do crédito de leitura do disco (`EBSByteBalance%`) abaixo de 70%. No da captação ele zerou antes das duas quedas, e o
  alarme ligaria 2 horas antes em 12/12 e 1 hora antes em 23/12. Nos outros dias não baixou de 86%.
- O alarme de memória do banco da captação passa de 50 MB por 10 minutos para 65 MB por 5 minutos. Pela medida de cada minuto, o antigo não teria
  ligado na queda de 12/12/2026, que o motivou, e o novo ligaria 59 minutos antes. O comentário que punha a causa daquela queda no crédito de CPU foi
  corrigido: o saldo estava em 261.
- O alarme de conexões do banco da captação passa de 12 para 9. O usuário das funções tem teto de 10 desde 13/12/2026, o banco não passou de 11 em
  duas semanas, e o alarme ficou calado na queda de 23/12. Com 9 ele ligaria às 08:01 daquele dia, e em nenhum outro.
- `tests/test_alarmes_do_banco_de_compras.py` ensaia os dez alarmes com as medidas reais dos dois bancos, minuto a minuto, inclusive as quedas de
  12 e de 23/12. Banco novo do Terraform ou do `contato/bancos.toml` sem os cinco alarmes não passa.
- O limite da memória do piloto tem de ser refeito em 26/12/2026, depois de um dia inteiro com o pacote 404 no ar.
- Na nuvem: 6 alarmes criados e 2 mudados no lugar. Nada muda nos bancos.
