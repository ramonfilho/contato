## Sem tag, 20/12/2026 (branch pedido-pelo-catalogo)

- A tela do piloto ganha `/pedido`: a secretaria escreve o que precisa em texto livre com a quantidade, o sistema encaixa o texto num item do
  catálogo federal e mostra código e descrição, ela confere ou troca por outro item e abre o pedido, que vira processo na etapa do pedido
  (sistema Edital com IA) e aparece em Processos de compra. O texto escrito fica gravado junto do item, mesmo depois da troca. Os formulários
  de usuário, de pedido e de Abrir processo e o botão Sair passam a levar token da sessão, e o envio sem ele é recusado. A migração 0035
  (número provisório) cria `item_do_pedido` com a regra de acesso por linha do processo. A mudança só vale depois da publicação.
- O encaixe do texto no catálogo foi refeito para acertar o pedido comum de prefeitura. Com o padrão que confere o item, ele acerta 44
  de 57 no item encaixado no gabarito e 33 de 44 numa lista separada que o ajuste não usou. A busca escrita em Trocar por outro item e
  não aplicada volta na página em vez de sumir. O login enviado por outro site é recusado.
