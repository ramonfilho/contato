## Sem tag, 27/12/2026 (branch item-do-pedido-2026-12-27)

**A palavra inteira vem na frente na sugestão imediata do item.** Quem digitava "poste" via posto de serviço, e quem digitava "bota" via bote, porque a raiz do Postgres
junta as duas palavras. A busca do item (`contato/encaixe_no_catalogo.py`) usa agora a regra de `contato/palavra_inteira.py`, a mesma da busca do alto da página. Nos 120
pedidos antigos, a sugestão imediata certa passou de 71 para 75.

**A escolha do item pelo modelo continua fora do ar.** O modelo põe em ordem os itens que a busca trouxe (`contato/escolha_do_item.py`), e a página pede essa ordem por
`acao=escolher`. Em pedidos novos ela não passa na régua de 9 em 10, e por isso o JavaScript que troca a sugestão na tela ainda não existe.

## O desenho novo da escolha do item (27/12/2026, à noite)

- **As compras do país por item** entram no banco pela migração 0067, em três tabelas: `lote_das_compras_por_item`, `compra_do_item` e `palavra_das_compras`. São 42 meses do arquivo aberto do governo federal (julho de 2023 a dezembro de 2026), 333 MB, que cabem nos 20 GB já contratados: perto de US$ 0,04 por mês de espaço, sem mudar a conta.
- **A carga** (`contato/jobs/chegada_das_compras_por_item.py`) baixa só o mês cujo arquivo mudou de tamanho e troca o mês inteiro numa transação. Um mês leva uns 5 segundos para ler e 1 para gravar no Mac. Ela ainda não está ligada no fluxo das 21:00.
- **A escolha** (`contato/escolha_do_item.py`): o banco separa os finalistas sem modelo, o Sonnet 5.6 responde duas vezes ao mesmo tempo (uma direta, outra pensando até 280 pedaços de palavra), e em 2,8 segundos vale a que pensou, senão a direta, senão a conta do banco. Nunca há aviso.
- **O que os pedidos lentos e caros tinham em comum:** o modelo pensava antes de responder. O tempo e o tamanho da resposta andam juntos (correlação de 0,99), e nos pedidos em que ele pensa demais a resposta direta acerta 20 de 30, contra 21 de 30 da pensada.
- **Três opções à vista** (Decisão 319): quando as duas respostas não concordam, a linha mostra até três itens que mudam a compra (concreto, aço, madeira), e nunca três tamanhos do mesmo. `PEDIDO_TRES_OPCOES=nao` desliga.
- **"Poste"**: quem escreve só o nome da coisa vê a coisa antes do serviço feito com ela (`encaixe_no_catalogo.produto_antes`).
- **Medida nos 100 do ajuste, pelo caminho do produto, com 3 pessoas ao mesmo tempo:** 77 certos na primeira, 85 contando as três, 94 entre as opções. Meio 2,15 s, 90% até 2,81 s, nenhum acima de 3 s, com a carga do Mac em 7. Custo no meio US$ 0.0089 e 36 de 100 acima de 1 centavo, já sem os 500 pedaços de palavra que o programa de medida acrescenta em cada pergunta. O desenho de antes acertava 66.
- **Falta:** a prova nova de 60, a medida com 1 pessoa, os testes de navegador e a suíte.
