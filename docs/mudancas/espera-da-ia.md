## Sem tag, 01/01/2027 (branch espera-da-ia)

Cada parte com IA espera o tempo que a API da Anthropic pede e tenta de novo sozinha. Antes, a recusa por excesso (429) e a do serviço cheio (529) faziam a parte desistir na hora, e a tela ficava com a sugestão do programa.

- **Um lugar só responde à recusa**, `contato/espera_da_ia.py`. Ele espera o que o cabeçalho `retry-after` pede, soma uma diferença sorteada entre as pessoas e para no prazo da parte. Sem o cabeçalho, a espera vai de 0,5 a 8 segundos, e seis recusas seguidas fecham a porta daquele modelo por 5 segundos, depois por 10, 20 e 40, até ele responder. O teto de gasto do mês também chega como 429 e não se repete, porque não passa esperando. As regras são as da documentação oficial, lida em 01/01/2027.
- **Enquanto corre a espera pedida, a mesma cópia não pergunta de novo ao mesmo modelo.** As segundas tentativas sem espera, das etiquetas e dos preços, deixam de piorar o excesso.
- **Item:** a pergunta só espera o que cabe nos 2,8 segundos dela. Senão, a linha segue na hora com a escolha do programa. Com o pacote 521, a espera continua atrás da pessoa por até 10 segundos, e a resposta fica guardada para o próximo pedido igual.
- **A conexão que cai depois de 5 segundos** não se repete na mesma chamada, porque a pergunta já foi paga. É o mesmo limite do pacote 521.
- **Verba, plano, motivo, as três de modelo, compras parecidas e preços:** a resposta da tela diz em `x-volte-em` (ou em `data-volte-em`, na lista) daqui a quantos segundos a IA volta. A página pede de novo sozinha e troca o que faltava. A cada recusa seguida ela espera mais: 5, 10, 20 e 40 segundos, e nunca menos do que a API pediu. O que a pessoa escolheu ou escreveu fica, e quem já escolheu a compra de modelo não pede a lista de novo. A nuvem congela a cópia quando a página sai, e por isso quem continua tentando é a página.
- **Preços:** com a lista ainda vazia, cada pergunta espera até 1 segundo, e o preço provisório entra logo. A página completa o resto depois, sem ninguém esperando.
- **A data do pedido acompanha a linha do plano.** Quando o motivo chegava antes da linha, a data ficava com a da linha que o programa tinha sugerido, e ia assim para o papel. Agora ela troca junto com a linha enquanto a pessoa não confirmou nem mudou o dia. O rascunho só guarda o dia que ela mudou.
- **Documentos:** o redator já esperava e tentava de novo por até 15 minutos. Agora ele respeita a espera inteira que a API pede, e não só 30 segundos dela.
- **O registro diz o nível da conta.** Cada pergunta deixa uma linha `pergunta-a-ia` no registro da função, com as tentativas, as recusas, os segundos esperados e, de cada limite por minuto, o total e o que resta.
- **O custo anotado é o do modelo que respondeu.** O Opus e o Sonnet saíam com o preço do Haiku. É o mesmo texto do pacote dos preços com o Sonnet.
- **A página dos preços não diz mais que a conferência "não respondeu".** Ela diz que a conferência ainda não terminou.

A prova está em `tests/test_espera_da_ia.py` e `tests/test_espera_da_ia_no_navegador.py`, com a API simulada.
