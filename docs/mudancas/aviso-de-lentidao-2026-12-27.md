## Sem tag, 27/12/2026 (branch aviso-de-lentidao-2026-12-27)

O aviso de que o sistema de compras ficou lento passa a chegar por e-mail antes da reclamação (Decisões 266 e 280). O que foi medido no ar em 27/12/2026: 80 pessoas usando ao mesmo tempo passam, e com 120
sete em cada dez cliques levaram mais de 3 segundos. Os alarmes que existiam só tocavam com erro.

- A tela escreve uma linha no registro quando a pessoa espera mais de 3 segundos por uma página. O limite dentro da função é de 2,7, porque o caminho até a pessoa leva até 0,26 em 9 de cada 10 pedidos. A linha leva só o nome
  da tela e o tempo, nunca o texto procurado. O que a página pergunta sozinha, com a pessoa já usando a tela, não conta.
- De 5 em 5 minutos, a função que já acordava as cópias lê essas linhas e as da consulta que esperou vaga no banco. Se nos 30 minutos anteriores não havia nenhuma, ela manda um e-mail em português, com quantas
  páginas, quais e a pior. A lentidão que continua não manda outro. Nas 20 horas antes da medida nenhuma consulta esperou vaga, e 6 chamadas da tela passaram do limite, em dois horários.
- O endereço não muda: o tópico dos avisos já entrega em ramon@bring-data.com, com a inscrição confirmada, e os 154 avisos dos últimos 40 dias foram entregues.
- O limite do alarme de memória do banco do piloto, prometido para 26/12, foi refeito com 728 períodos de 5 minutos: o menor máximo foi 79 MB. Os 65 MB continuam.
- A operação `dado_de_teste.apagar` aceita `prova`, o começo do e-mail dos usuários de uma prova, e tira só os dela (migração 0057). A de sempre, sem o campo, não mudou.

Custo por mês: nenhum. A leitura do registro não cobra, e os e-mails cabem nos 1.000 grátis do mês. Para voltar atrás, basta publicar a versão anterior: a migração só acrescenta uma função.
