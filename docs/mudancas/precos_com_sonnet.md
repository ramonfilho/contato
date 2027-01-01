## Sem tag, 01/01/2027 (branch precos_com_sonnet)

- Quem lê as compras em dúvida na pesquisa de preços é o Sonnet 5.6, no lugar do Haiku 5.5 (`MODELO_PADRAO`, em `contato/juiz_dos_precos.py`). A variável `CONTATO_PRECOS_MODELO` volta para o Haiku sem mudar código.
  Medido no Mac em 01/01/2027, com 25 casos de Contagem e 3 rodadas de cada modelo no mesmo código. O valor ficou certo nas 3 rodadas em 7 casos contra 6 do Haiku, a até 25% do preço pago, em 12 contra 9, a até 50%,
  e em 18 contra 15, a até 3 vezes. A régua da distância ainda não foi aprovada, e por isso nenhum desses números é nota.
  O custo foi de 3,98 centavos de dólar por item na média, contra 0,31. A conferência inteira terminou em até 24,5 segundos, contra 56,9.
- A palavra sozinha não recusa mais uma compra. "Kit", "com ponta", "com efeitos", "adulto e infantil", "multifuncional" e a coisa "para" o item viram dúvida, e a IA lê a compra inteira (`_so_pela_palavra`, em
  `contato/leitura_das_compras.py`). O programa recusava a tesoura "com ponta arredondada", a "linha lisa para pedreiro" e a "guache 12 cores - kit 1", que eram as certas. A recusa por medida, por cor, por material e por
  serviço continua com o programa.
  A compra com essa palavra não dá o preço que aparece antes da IA e não ocupa o lugar de outra na busca.
  Medido nos mesmos 25 casos, com 3 rodadas: os casos em que toda recusa tem motivo verdadeiro foram de 17 para 22, e as páginas sem nenhum erro, de 6 para 10. Nos 10 casos que a
  mudança alcança, a conta dos valores certos ficou igual nas três distâncias. Nos 25, ela caiu de 7 para 6, de 12 para 11 e de 18 para 17, pela
  variação entre rodadas do dispenser e da cascata de LED, que a mudança não alcança. `REGRA_DA_LEITURA` passa a 6.
