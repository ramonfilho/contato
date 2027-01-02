## O rastro de cada chamada de IA (02/01/2027)

- **Por quê.** É o passo 3 dos nove passos. Até aqui a tabela `chamada_de_ia` guardava só os tokens, o custo e o estado, e ninguém conseguia ver o que a IA leu nem o que respondeu.
- **O que se grava.** A pergunta com a lista, letra por letra, a resposta e a versão da instrução. A versão é o resumo do texto da instrução, que está no código.
- **O modelo.** A coluna já existia, e dizia Haiku mesmo quando quem respondia era o Opus, na escolha do item. Agora ela diz o modelo pedido à rede. O preço continua calculado como antes, e as linhas antigas não mudam.
- **De quem é.** A pergunta que termina depois da página era gravada com o pedido seguinte, com a parte e a compra dele. Agora ela fica com a parte e a compra de quem perguntou.
- **CPF.** Ele sai antes de a pergunta ir à rede e, de novo, antes de a linha entrar no banco.
- **Peso.** Medido no Mac com a lista cheia: até 0,2 milésimo de segundo a mais na tela por consulta. O banco grava depois, sem a tela esperar. Um pedido completo soma perto de 23 KB, e 20 pessoas com 20 pedidos por dia somam perto de 9 MB por dia.
- **Se falhar.** A chamada segue normal, e a linha do custo entra sem o rastro.
- **Banco.** As colunas vêm da migração 0080, que sobe antes, num pacote só de banco. O código funciona sem ela.
- **Quem lê.** Nenhuma tela e nenhuma operação devolve os textos. O papel que lê em nome da pessoa não alcança a tabela.
- **Fora.** O agente redator, que está desligado no ar, e a busca por sentido, que não passa por esta tabela.
- **Desfazer.** Voltar este pacote. Os textos já gravados saem com `scripts/desfaz_o_banco_ate_a_0079.sql`.
