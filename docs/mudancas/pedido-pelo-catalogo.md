## Sem tag, 20/12/2026 (branch pedido-pelo-catalogo)

- A tela do piloto ganha `/pedido`: a secretaria escreve o que precisa em texto livre com a quantidade, o sistema encaixa o texto num item do
  catálogo federal e mostra código e descrição, ela confere ou troca por outro item e abre o pedido, que vira processo na etapa do pedido
  (sistema Edital com IA) e aparece em Processos de compra. O texto escrito fica gravado junto do item, mesmo depois da troca. Os formulários
  de usuário e de pedido passam a levar token da sessão, e o envio sem ele é recusado. A migração 0034 (número provisório) cria
  `item_do_pedido` com a regra de acesso por linha do processo. A mudança só vale depois da publicação.
