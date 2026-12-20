## Sem tag, 20/12/2026 (branch pedido-pelo-catalogo)

- A tela do piloto ganha `/pedido`: a secretaria busca o item no catálogo federal, põe a quantidade e abre o pedido, que vira processo
  na etapa do pedido (sistema Edital com IA) e aparece em Processos de compra. A operação `pedido.abrir` abre o processo e grava os itens
  numa transação só, e a migração 0035 (número provisório) cria `item_do_pedido` com a regra de acesso por linha do processo. A migração
  do cadastro de usuários passa de 0031 para 0032, porque a main ficou com duas 0031. A mudança só vale depois da publicação.
