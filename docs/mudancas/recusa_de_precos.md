## Sem tag, 31/12/2026 (branch recusa_de_precos)

- A pesquisa de preços que saiu do ar no #506 volta, com um programa antes da IA (`ler`, em `contato/leitura_das_compras.py`). Ele lê cada compra achada e diz se ela entra, sai ou fica em dúvida.
  A recusa clara sai dele, com o trecho da compra que prova o motivo.
- A IA recebe só as dúvidas, com as medidas que o programa já leu, e não contraria nenhuma. A resposta tem uma linha por compra: ENTRA, FALTA, SAI ou TAMANHO.
- A recusa da IA só vale com um trecho que está na compra e um motivo que não fala de medida, de cor nem de material. Sem prova, a compra fica fora da conta com "não deu para confirmar".
- A demora vinha da segunda leitura, que punha 20 compras numa pergunta só. O pensamento passava do teto de 4.000 tokens, a resposta cortada ia para o lixo e a pergunta era paga de novo.
  Agora vão 5 compras por pergunta, a linha inteira que chegou se aproveita, e só a compra sem resposta volta.
- O primeiro preço sai do programa, sem esperar a IA. Se ela não responde, o item termina com o que o programa conferiu, sem aviso de tentar de novo.
- "250 a 300 litros" é uma faixa, e a medida vale entre as duas pontas. O nome com vírgula no número ("agulha 40 x 1,2 mm") não se parte mais.
- A embalagem dentro da outra conta pelo total: "caixa com 25 pacotes de 100" são 2.500.
- O aluguel de um aparelho ou de um veículo não é mais tratado como serviço de um contrato só. Sem a medida no pedido, a página pergunta se o preço é por dia, por mês ou por quilômetro.
- O modelo se troca na variável `CONTATO_PRECOS_MODELO`. Sem ela, é o Haiku 5.5. Quem muda uma regra da leitura soma um em `REGRA_DA_LEITURA`, e as compras são lidas de novo.
- O pedido de uma palavra só ("tablet") avisa que o preço muda com o tipo, e o do pacote sem tamanho diz de que tamanho são os preços.
- A medida sugerida que não dá valor (o freezer por diária ia de R$ 22 a R$ 277) dá lugar à seguinte, e o preço não some depois da conferência.
- A troca para o Sonnet 5.6 não manda mais o pedido que ele recusa, que é o de desligar o pensamento.
- No pedido com vários itens, cada item tem a busca dele, seis ao mesmo tempo, e o preço entra na linha assim que chega. Antes de mostrar um, o sistema refazia a busca de todos.
  Com três compras do último ano que dizem tudo, o preço que aparece antes da conferência não procura as antigas.
- "Carga" e "recarga" no começo de uma compra são serviço, quando o pedido é da coisa: o extintor novo não sai mais com o preço de encher um usado.
- O aviso "O pedido não diz quanto vem em cada pacote" lê também o que a pessoa escreveu, e não só a descrição do Catálogo Federal.
- A resposta da IA que volta vazia conta como falta de resposta. O item fica com o preço provisório, e não fecha sem preço.
- O pedido que diz "unidade" sai com o preço de uma unidade, sem pergunta. A compra por caixa entra dividida por quantas vêm nela, e a que tem o preço da caixa sem dizer quantas vêm fica fora, com o motivo.
  Antes a caneta azul ficava sem preço, e a página só oferecia a caixa com 50, a R$ 25,00 cada.
- A medida mais provável já vem no valor e não some quando as compras dela discordam: sai "Valor incerto", com o menor e o maior preço. Entre o metro e o rolo também. Nenhuma medida segura mais o envio.
- A página só oferece outra medida quando há pelo menos duas.
- O valor dez vezes acima ou abaixo da maioria das compras lidas nunca sai como "Resolvido". O preço por quilo num pedido por unidade também não.
- A "Embalagem 100.0 UN" conta como 100 unidades. A caneta "material: metal" não dá mais o preço da "material: plástico".
- A conta dos preços passa a ser a 3. A compra enviada com a conta 2 continua com o valor com que passou.
- O item cujo nome é uma palavra comum, como balde, bombona, motor, frasco e garrafa, aceita o "entra" da IA e dá o preço que aparece antes dela. O programa tirava da compra o próprio nome do item, e a página
  dizia "Não deu para confirmar pelo texto que esta compra é do mesmo item" em compras iguais ao pedido.
- Com o banco ocupado, a lista de compras pode chegar tarde demais para a IA ler. O item não fecha mais sem leitura: ele volta sozinho na chamada seguinte, e o preço provisório continua na tela. O que a IA já leu
  fica guardado e não se paga de novo (`precos.guardar` com `so_respostas`).
