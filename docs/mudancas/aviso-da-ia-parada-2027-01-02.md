## O e-mail de lentidão avisa também quando a IA para de responder (02/01/2027)

- **Por quê.** Sem a IA, a tela segue com a escolha do programa comum, e a equipe não ficava sabendo. Ramon, 02/01/2027, às 09:59: "Decisão 39. Sim."
- **Quando sai.** Com 3 falhas em 5 minutos, contadas pela hora de cada chamada e somando todas as partes. Falha é a chamada que passou do tempo, foi recusada ou deu erro.
- **O que diz.** Cada parte, quantas falhas, desde que hora e o que a pessoa vê enquanto isso.
- **Não repete.** O silêncio é o do aviso de lentidão, de 30 minutos. Cada parte tem o dela, e a que falha o dia todo não esconde a outra que parou depois.
- **Custo.** A consulta que passa de 1 centavo de dólar, o teto de 22/12/2026, também manda um e-mail. A pesquisa de preços, o redator e a leitura da noite ficam fora, porque não têm esse teto por envio.
- **Tempo.** A IA que passa do prazo da parte é cortada pelo programa, e já conta como falha. A demora que não chega ao corte não é medida, porque o registro não guarda a duração.
- **Como funciona.** `contato/chamadas_de_ia.py` já grava cada chamada, e agora escreve também uma linha curta no registro da função do banco. É só gravação: a IA, a pergunta, o prazo e o que vai ao banco não mudam. Se a linha não sai, a chamada segue normal.
- **Fora do aviso.** A busca por sentido, que é um modelo próprio, não grava as falhas dela. A falha em ler a chave da IA acontece antes da chamada, e também não vira linha.
- **Desfazer.** Voltar este pacote. Nada no banco nem na nuvem muda de forma.
