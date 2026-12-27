## Sem tag, 27/12/2026 (branch consertos-da-pagina-2026-12-27, no lote 28)

Consertos da página da compra, achados no uso das telas no motor do Safari e no do Chrome.

- **O primeiro clique chega.** Na tela Usuários, o clique em Salvar o que aprova logo depois de escrever o nome da secretaria se perdia, porque a página mudava de lugar na saída do campo. O lugar do nome inteiro já fica guardado, e o nome não alarga mais a coluna da tabela. O que muda a altura da página na saída de um campo espera o botão do mouse soltar (`depoisDoClique`, em `contato/tela_estatica/tela.js`).
- **A busca que passa de 20 segundos** em Compras parecidas devolve o botão Procurar de novo, e o sistema segue procurando sozinho por mais 20 segundos. A lista que chega depois entra sozinha. Quem já marcou uma compra fica com a lista dele, e um botão traz a nova.
- **Nada anda em Compras parecidas** quando a resposta chega: a barra do pé da janela não muda de tamanho.
- **Quem usa o teclado** não fica com o botão da vez embaixo da barra do pé da janela.
- **A página do documento que ainda não tem texto** ganha o botão Voltar para a compra.
