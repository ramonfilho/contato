## Sem tag, 01/01/2027 (branch precos-outro-numero)

- A compra que diz outro número para a mesma medida do pedido sai da pesquisa de preços, com os dois números no motivo: "pede 70 cm, e esta é de 80 cm" (`_outro_numero`, em `contato/leitura_das_compras.py`).
  Vale para o tamanho, a numeração do produto e o número de cores, LEDs, peças, portas e furos. Antes havia uma folga de 15%, e a porta de 80 cm entrava no preço da de 70.
- A mesma medida noutra unidade continua servindo: 700 mm, 70 cm e 0,70 m são iguais, e a polegada aceita a diferença de arredondar (1/2 polegada é 12 ou 13 mm).
- O pedido que diz "no mínimo", "até", "aproximadamente" ou uma faixa ("35 a 40 mm") continua dizendo o que aceita.
- A compra que não diz o número não é recusada por ele. A que diz dois dos três lados ganha o aviso "não diz todas as medidas".
- Cada lado do pedido precisa do seu na compra: o prego 2 1/2 x 12 não passa mais pelo 12 x 12. A fração é lida inteira, e os três lados colados ("60X40X2MM") também.
- O número que o Tribunal escreve sem a vírgula ou sem a barra tem as duas leituras: "4 80 X 50" também é 4,80 x 50, e "25 MM X 1 2" também é 25 mm x 1/2. A bucha certa saía por isso.
- Peso, volume, folhas, potência, porcentagem, lugares, gavetas e bocas seguem como estavam.
- `REGRA_DA_LEITURA` passa a 7, e as compras são lidas de novo.
