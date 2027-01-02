## Sem tag, 02/01/2027 (branch pagina-do-pedido-rodadas-3-2027-01-02)

### Seguir sem modelo

- O Ramon pediu que a compra que serve de modelo não impeça o pedido de ficar completo.
- Quem avança sem nenhuma compra marcada é perguntado uma vez. Com o sim, a compra segue sem modelo, e as etapas 1 e 2 ficam verdes.
- A escolha é gravada mesmo quando a lista das três ainda não chegou.
- Os campos que contam continuam sete: quem pede, o motivo, a data, o endereço, a entrega, o plano anual e a verba.
- Prova: `tests/test_modelo_em_tres.py`, e a página aberta no motor do Safari, em 1385 e em 390.

### Cadastrar uma pessoa, na lista de Quem pede

- A linha fica logo antes de Seguir com um responsável não cadastrado. Só a vê quem cria os acessos da secretaria e o setor de compras. O link que ficava embaixo do campo saiu.
- A tela Usuários ganhou o caminho de volta ao pedido. Quem cadastra volta à mesma compra, com a pessoa nova já escolhida.
- O número de uma compra de outra secretaria é ignorado, e a secretaria da pessoa nova continua a vir do acesso de quem cadastra.
- Antes, nos pedidos que já tinham passado pelo estudo, ir ao cadastro apagava o que estava escrito, e a compra marcada como modelo se perdia em qualquer pedido. Agora os dois voltam pela cópia guardada na aba, que some quando a pessoa sai do sistema.
- Prova: `tests/test_quem_pede.py`, `tests/test_quem_cria_acessos.py`, e a página aberta no motor do Safari nos dois perfis, com o teclado.

### O quadro do modelo na página da compra

- As três parecidas ficavam à vista só na página do pedido. Na página da compra, a que segue sem modelo mostrava só a palavra Nenhuma, sem opção para escolher.
- Agora o quadro diz quem escolheu assim e quando, com as três e o botão Usar a compra marcada como modelo. Depois que o estudo começa a ser escrito, fica só a frase.
- Prova: `tests/test_modelo_em_tres.py`, e a página aberta no motor do Safari, em 1385 e em 390, com um pedido de papel e de um item fora do catálogo.

### Editar pedido sem perder o que foi escrito

- Mudar a quantidade ou a unidade, ou tirar uma linha, deixa como estavam o modelo, o plano anual, a verba, o motivo, a entrega e quem pede.
- A frase pronta do motivo sai com as quantidades novas. O motivo escrito à mão fica no campo. Se ele cita um item ou uma quantidade que mudou, uma linha cinza pede para conferir.
- Os tamanhos de um item com outra quantidade ficam escritos, e esperam a pessoa conferir, porque a soma já não fecha.
- O item novo, ou trocado por outro, pergunta de novo o modelo e o plano anual, e uma frase diz por quê. O quadro amarelo saiu.
- O estudo técnico e os preços seguem a regra de antes. Não há migração: só muda o corte gravado em `troca_do_item`. As edições já gravadas continuam como estavam.
- Prova: `tests/test_troca_do_item.py`, e a página aberta no motor do Safari em 1385, só com o ajuste. O item novo e o caso misto foram vistos só nos testes do servidor.
