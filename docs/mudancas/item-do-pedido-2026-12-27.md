## Sem tag, 27/12/2026 (branch item-do-pedido-2026-12-27)

**A palavra inteira vem na frente na sugestão imediata do item.** Quem digitava "poste" via posto de serviço, e quem digitava "bota" via bote, porque a raiz do Postgres
junta as duas palavras. A busca do item (`contato/encaixe_no_catalogo.py`) usa agora a regra de `contato/palavra_inteira.py`, a mesma da busca do alto da página. Nos 120
pedidos antigos, a sugestão imediata certa passou de 71 para 75.

**O mesmo texto nunca paga duas vezes** (Ramon, 27/12/2026: "Não tem como isso fichar cacheado?"). O item que o modelo terminou de escolher fica guardado para todas as secretarias
(`contato/item_ja_escolhido.py`, na tabela que já guardava as respostas das compras parecidas, sem migração nova), e a próxima linha com o mesmo texto já abre com ele. Maiúscula, acento que falta,
plural, espaço e unidade escrita de outro jeito são o mesmo texto. Número, medida, ordem das palavras e o acento que a pessoa pôs mudam a coisa: 9 m não é 11 m, e maca não é maçã.
A resposta é de uma prefeitura só. O número dela no banco entra na chave, porque o cadastro não tem o CNPJ, e quem o põe é a função do banco, pelo cadastro da pessoa que pede. Duas prefeituras
no mesmo banco nunca dividem a resposta de um texto digitado, nem a lista do que falta pensar. O programa do Mac, que não tem pessoa, diz o nome curto (`--prefeitura contagem`).

**A linha que recebe a escolha, no navegador.** `tests/test_pedido_no_navegador.py` prova nos motores do Safari e do Chrome que a sugestão da busca fica na tela enquanto o modelo pensa, que a escolha
dele entra no lugar dela, e que o item trocado pela pessoa fica, antes e depois de a escolha chegar, até o pedido gravado.

**A escolha da pessoa sempre vence.** A troca se perdia quando a linha era consultada de novo e o item não estava na lista da busca, porque só o modelo o tinha achado. Agora a página manda, com o item, o
texto de que ele saiu, e o servidor o mantém quando o texto é o mesmo. Vale quando ela volta à página, quando o texto muda e volta, quando a procura por outro nome não acha nada e quando a consulta não
responde (o item guardado aparece no Abrir pedido, antes de gravar). A resposta que chega depois também não troca o que ela escolheu, nem quando ela clicou no item que já estava, nem quando ela escolheu
na lista com uma procura ainda correndo.

**Texto pensado antes.** `scripts/pensa_os_itens.py` roda no Mac, pela assinatura, e pensa até o fim cada texto que a prefeitura já comprou. São duas leituras, e uma terceira quando elas discordam, e aí a
linha mostra as três opções. Em 98 textos de Contagem: 10,3 s por texto no meio, 15,9 s em 90%, 22,6 s no pior, com 3 ao mesmo tempo, e 31 com dúvida. São 6.394 textos diferentes nos contratos do município (7 horas).

**Texto novo** continua em até 3 segundos e até 1 centavo de dólar. Quando o pensamento é cortado, a linha mostra as três opções, nada fica guardado e o texto entra na lista do que falta pensar.

**O acerto nos 100 do ajuste, separado:** texto já pensado, 82 no primeiro item e 89 contando as três opções, que aparecem em 23. Texto novo, 77 no primeiro e 87 contando as três, que aparecem em 48.
Modelo maior (Opus 5.6), mais esforço e a lista com os itens dos nomes deram de 79 a 82 no primeiro item: o que sobra é o pedido que não diz o bastante, e não falta de pensamento.

### O desenho novo da escolha do item (27/12/2026, à noite)

- **As compras do país por item** entram no banco pela migração 0067, em três tabelas: `lote_das_compras_por_item`, `compra_do_item` e `palavra_das_compras`. São 42 meses do arquivo aberto do governo federal (julho de 2023 a dezembro de 2026), 333 MB, que cabem nos 20 GB já contratados: perto de US$ 0,04 por mês de espaço, sem mudar a conta.
- **A carga** (`contato/jobs/chegada_das_compras_por_item.py`) baixa só o mês cujo arquivo mudou de tamanho e troca o mês inteiro numa transação, sem apagar linha, porque o usuário do banco no ar não tem essa permissão: a troca que apagava passava nos testes e seria recusada no ar. Um mês leva uns 5 segundos para ler e 1 para gravar no Mac. Ela ainda não está ligada no fluxo das 21:00.
- **Resposta cortada pelo tempo ou pelo teto nunca é guardada**, porque ela acertou 4 de 10 e a inteira 47 de 50. A chave leva o texto, a instrução, o modelo, o esforço e o número da prefeitura, e nunca os finalistas. Vale 180 dias, e só com o item ativo no Catálogo.
- **A escolha** (`contato/escolha_do_item.py`): o banco separa os finalistas sem modelo, e o Sonnet 5.6 pensa sobre os 12 primeiros, até 280 pedaços de palavra. Ao mesmo tempo o Haiku 5.5 responde a mesma pergunta na hora e diz os nomes que o Catálogo usa. Em 2,8 segundos vale a resposta que pensou. Sem ela, vale o item em que dois dos três que não pensaram concordam (o Haiku, a conta do banco e a conta com os nomes), e depois o Haiku ou a conta. Nunca há aviso.
- **O que os pedidos lentos e caros tinham em comum:** o modelo pensava antes de responder. O tempo e o tamanho da resposta andam juntos (correlação de 0,99), e nos pedidos em que ele pensa demais a resposta direta acerta 20 de 30, contra 21 de 30 da pensada.
- **Três opções à vista** (Decisão 319): quando ninguém mais concorda com o primeiro item, a linha mostra até três que mudam a compra (concreto, aço, madeira), e nunca três tamanhos do mesmo. `PEDIDO_TRES_OPCOES=nao` desliga.
- **O custo abaixo de 1 centavo.** A resposta direta era do Sonnet e custava 10 vezes mais sem acertar mais nos pedidos em que o pensamento é cortado. Ela passou para o Haiku, e a pergunta comprida demais perde o fim das descrições (`LETRAS_DA_PERGUNTA`). Testados e deixados de fora: 8 finalistas em vez de 12 (69 certos em vez de 76), teto de pensamento em 200 (73), e pular o modelo quando a conta do banco separa o primeiro com folga (acertava menos em toda folga). A parte fixa da pergunta do Sonnet tem 350 pedaços, abaixo do mínimo de 512 do cache, e guardá-la pouparia no máximo US$ 0,0007.
- **"Poste"**: quem escreve só o nome da coisa vê a coisa antes do serviço feito com ela (`encaixe_no_catalogo.produto_antes`).
- **Medida nos 100 do ajuste, pelo caminho do produto, com 3 pessoas ao mesmo tempo:** 77 certos na primeira, 81 contando as três quando aparecem, 94 entre as opções, com as três à vista em 25. Tempo no meio 2,26 s, 90% até 2,80 s, pior 2,81 s, com a carga do Mac em 11. Custo no meio US$ 0,0054 e no pior US$ 0,0092, com os nomes fora do cache. Os pesos da conta foram aprendidos nestes 100.
- **A prova, uma vez só, em 60 compras de 2025 e 2026 de prefeituras que nenhum conjunto tinha usado** (40 materiais e 20 serviços, os 588 órgãos sorteados fora da tabela): **51 certos na primeira, 52 contando as três, 56 entre as opções**, pelos dois juízes. As três apareceram em 9. Tempo no meio 1,83 s, pior 2,81 s. Custo no meio US$ 0,0059, pior US$ 0,0098. **Não passa** na régua de 54 na primeira e 60 entre as opções.
- **O que os 9 erros têm em comum:** em 6 deles o pensamento foi cortado pelo teto ou pelo prazo. Quando o modelo terminou de pensar, acertou 47 de 50, e quando foi cortado, 4 de 10. Em 7 a família estava certa e a variante não (dieta enteral, lixeira, celular, muda), e nos 4 que nem estavam entre as opções, 2 são dietas enterais e 2 têm outro nome no Catálogo ("vaso" para jardineira, "HORTÊNCIA" com c).
- **Falta:** a prova com 60 compras que esta peça nunca viu, por outro agente, a passada inteira dos 6.394 textos e a carga deles no banco, a medida com 1 pessoa na tela e ligar a chegada dos meses no fluxo das 21:00.
