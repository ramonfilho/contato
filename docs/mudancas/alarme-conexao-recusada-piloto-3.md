## Sem tag, 22/12/2026 (branch alarme-conexao-recusada-piloto-3)

- O banco do piloto ganha o alarme `carga-mapa-compras-banco-conexao-recusada` (Decisão 122 do chat do Escritório). A função dele devolve a falha como resposta, e por isso o alarme de erros não via a conexão recusada: as 25 recusas de 21/12/2026 às 19h não acenderam nada.
- Um filtro no registro da função (`aws_cloudwatch_log_metric_filter.compras_banco_conexao_recusada`, em `carga_mapa/terraform/alerta.tf`) conta as linhas com `[compras-banco]`, `OperationalError` e `nao deu para abrir`. O alarme liga com 1 linha em 5 minutos e manda e-mail pelo tópico do alerta. O padrão achou 31 linhas no registro desde 15/12/2026, as 25 de 21/12 e 6 de 22/12 às 14h.
- O papel da publicação ganha `logs:PutMetricFilter` no grupo de log da carga (`infra/github/main.tf`, regra GruposDeLog). O teto da publicação já deixava.
- O código da função não muda. Os testes novos em `tests/test_alarmes.py` conferem o filtro e o alarme, e fazem a função de verdade tentar abrir um banco que recusa a conexão para conferir que a linha dela tem os três termos e não tem a senha.
