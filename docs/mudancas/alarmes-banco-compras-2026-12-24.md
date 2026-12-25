## Sem tag, 24/12/2026 (branch alarmes-banco-compras-2026-12-24)

- O banco do piloto de compras (`compras-piloto`) ganha quatro alarmes em `carga_mapa/terraform/banco_compras_alarmes.tf`. Até aqui só o banco da
  captação tinha alarme de CPU, conexões, crédito de CPU e memória.
- Os limites saem de 1.850 períodos de 5 minutos deste banco, de 18 a 24/12/2026: CPU média de 30% ou mais em 3 de 4 períodos, 9 conexões ou mais
  em 2 de 3 (o teto do usuário das funções é 10), saldo de crédito abaixo de 200 e memória livre abaixo de 65 MB por 10 minutos.
- Avisam pelo tópico `carga-mapa-alerta`, como os outros. Custo: US$ 0,40 por mês.
- `tests/test_alarmes_do_banco_de_compras.py` confere que cada um existe e ensaia o valor que o liga e o pior da semana, que não liga.
- Na nuvem: 4 recursos criados. Nada muda no banco.
