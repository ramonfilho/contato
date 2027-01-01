## Sem tag, 01/01/2027 (branch complete-o-pedido-desenho)

**Complete o pedido: o motivo por clique, menos campos e nenhum tamanho no que não é roupa nem calçado.**

- O motivo é um clique no que aconteceu (Acabou, Quebrou, O contrato vence, Ordem da Justiça, Atividade nova ou Outro motivo) e uma linha para o uso. O programa monta a frase dos documentos. O aviso de que falta o porquê só some com o clique e a linha, e uma palavra solta, como "ok", não basta. O item que já diz para que serve, como "freezer para guardar vacina", só espera o clique.
- A prioridade e a ligação com outro pedido saem da página e do documento do pedido, que também deixa de dizer que segue o artigo 7 do Decreto 1.316/2024. `PARA_O_GOVPLAN`, em `contato/complemento_do_pedido.py`, põe tudo de volta. O que o pedido antigo já tinha continua gravado.
- O pedido de antes, com o motivo escrito numa caixa, abre com o texto dele, que vale até a pessoa responder do jeito novo.
- Entrega: a pergunta do intervalo só aparece com 2 entregas ou mais, e "dias" ou "dias úteis" fica no campo do prazo. Sem JavaScript, o intervalo aparece na página que volta.
- A página não pergunta mais o que muda o preço e não procura essas perguntas, o que levava até 60 segundos. Elas continuam na página da compra, depois de confirmar.
- O item só é dividido em tamanhos quando a própria peça varia. A bolinha de tênis de mesa saía em números de calçado, e a graxa para calçado também. A divisão errada que ninguém confirmou some do pedido de antes.
- Faixa do alto: o nome cortado ainda diz "e mais 1". Fechado o aviso verde, o lugar dele fecha junto.
- Medida no pedido de bolinha com camiseta, nos dois motores: de 46 para 22 campos. Até confirmar com o motivo dito e sem tamanho errado, de 12 para 4 cliques. Nove dos 12 eram para apagar os tamanhos da bolinha.
- Sem migração. A tela e a função do banco sobem juntas.
