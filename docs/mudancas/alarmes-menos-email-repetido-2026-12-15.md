## Sem tag, 15/12/2026 (branch alarmes-menos-email-repetido-2026-12-15)

- O alarme `carga-mapa-laco-pncp-com-erro` (o leitor de 15 minutos do Portal) passa a ligar só quando duas horas
  seguidas tiveram, cada uma, 3 rodadas com erro ou mais (`evaluation_periods = 2` e `datapoints_to_alarm = 2`, em
  `carga_mapa/terraform/laco.tf`). Antes bastava 1 hora com 3 erros, e a queda do Portal de madrugada mandou 1 e-mail
  em 14/12/2026 às 04:39 e outro em 15/12/2026 às 04:40, com volta ao normal às 05:24 nos dois dias. Os outros alarmes,
  as quatro regras do EventBridge e as assinaturas de e-mail ficam como estavam. A mudança só vale depois da publicação.
