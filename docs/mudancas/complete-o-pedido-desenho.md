## Sem tag, 01/01/2027 (branch complete-o-pedido-desenho)

**Complete o pedido: o motivo por clique, menos campos e nenhum tamanho no que não é roupa nem calçado.**

- O motivo é um clique no que aconteceu (Acabou, Quebrou, O contrato vence, Ordem da Justiça, Atividade nova ou Outro motivo), e o programa escreve a frase com a secretaria, as quantidades e os itens. Ela aparece pronta, e a pessoa pode mudar. O clique sozinho cala o aviso da falta e libera o PDF. Só Outro motivo pede uma linha.
- O texto que a pessoa mudou não se troca sozinho quando ela clica em outro motivo. O botão Usar a frase pronta troca.
- A prioridade e a ligação com outro pedido saem da página e do documento do pedido, que também deixa de dizer que segue o artigo 7 do Decreto 1.316/2024. `PARA_O_GOVPLAN`, em `contato/complemento_do_pedido.py`, põe tudo de volta. O que o pedido antigo já tinha continua gravado.
- O pedido de antes, com o motivo escrito numa caixa, abre com o texto dele, que continua valendo.
- Entrega: a pergunta do intervalo só aparece com 2 entregas ou mais, e "dias" ou "dias úteis" fica no campo do prazo. Sem JavaScript, o intervalo aparece na página que volta.
- Nenhuma página pergunta mais o que muda o preço nem procura essas perguntas, o que levava até 60 segundos. A pesquisa das medidas continua, e o redator segue usando a sugestão dela. A página aberta antes da publicação ainda grava a resposta que a pessoa escreveu.
- O item só é dividido em tamanhos quando a própria peça varia. A bolinha de tênis de mesa saía em números de calçado, e a graxa para calçado também. A divisão errada que ninguém confirmou some do pedido de antes.
- Faixa do alto: o nome cortado ainda diz "e mais 1". O aviso verde fica ao lado do título, e no celular fica mais baixo. Do fim da barra até o título eram 96 pontos no computador e 112 no celular, e são 22 e 82.
- São duas colunas no máximo, e a verba que sobraria sozinha ocupa a linha inteira.
- Quando a IA não ordena as verbas, um aviso em destaque toma o lugar da frase "A verba está pronta para você conferir" (entrada 1409 do registro de decisões, 01/01/2027). Ele diz o motivo e a orientação, e tem o botão Tentar de novo, que abre depois de 30 segundos. A primeira opção do programa fica selecionada, e a que a pessoa escolheu não muda. O motivo fica gravado no pedido, junto da origem da sugestão.
- O aviso já aceita o tempo que a IA pede. Falta a chamada trazer o cabeçalho `retry-after`, que se lê em `contato/juiz_da_base_de_leitura.py`. O modelo e a pergunta a ele não mudam.
- Medida no pedido de bolinha com camiseta, nos dois motores: de 46 para 21 campos, e mais um, a frase pronta, depois do clique. Até confirmar com o motivo dito e sem tamanho errado, de 12 para 3 cliques. Nove dos 12 eram para apagar os tamanhos da bolinha.
- Sem migração. A tela e a função do banco sobem juntas.
