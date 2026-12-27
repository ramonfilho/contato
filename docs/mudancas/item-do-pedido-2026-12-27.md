## Sem tag, 27/12/2026 (branch item-do-pedido-2026-12-27)

**A palavra inteira vem na frente na sugestão imediata do item.** Quem digitava "poste" via posto de serviço, e quem digitava "bota" via bote, porque a raiz do Postgres
junta as duas palavras. A busca do item (`contato/encaixe_no_catalogo.py`) usa agora a regra de `contato/palavra_inteira.py`, a mesma da busca do alto da página. Nos 120
pedidos antigos, a sugestão imediata certa passou de 71 para 75.

**A escolha do item pelo modelo continua fora do ar.** O modelo põe em ordem os itens que a busca trouxe (`contato/escolha_do_item.py`), e a página pede essa ordem por
`acao=escolher`. Em pedidos novos ela não passa na régua de 9 em 10, e por isso o JavaScript que troca a sugestão na tela ainda não existe.
