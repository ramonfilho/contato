## Sem tag, 26/12/2026 (branch compras-parecidas-de-fora-27-de-30-2026-12-26)

- O documento da compra de outro órgão pode estar em Word e também em PDF escaneado, no mesmo edital. A leitura (`contato/entrega_do_edital_de_fora.py`) abria no máximo 2 arquivos por compra, e dois
  escaneados na frente deixavam o Word de fora. O arquivo que não dá texto deixa de gastar uma dessas 2 vagas, com até 4 arquivos abertos no total. Depois dele vem primeiro o que se diz em Word, depois
  o que não diz o formato e por fim o PDF. O tempo de cada compra continua em 40 segundos.
- O "não tem o documento" guardado antes desta mudança deixa de valer (`JEITO_DE_PROCURAR` em `contato/deposito_de_um_dia.py`).
- A compra de fora fica selecionada mais cedo. A função (`conferidas`, com os `cartoes` da tela) diz qual é assim que nenhuma que vem antes pode ter o documento, e a página não espera mais a
  conferência das outras nem da reserva. Até lá ela pergunta a cada 1,5 segundo, e o preparo dos documentos continua sendo pedido a cada 6. Depois de selecionar sozinha, a página só troca com
  o clique da pessoa, e não seleciona nada quando ela já escolheu, também em Contagem.
- Cada cartão de Contagem ganhou a etiqueta que os de fora já tinham: a mesma coisa que o pedido, parecida ou sem relação. O que a busca já disse vem com o cartão. Das outras a página pergunta
  depois (`acao=relacoes`), com a mesma pergunta que escolhe as 3 e uma compra por vez, e a resposta entra num lugar já guardado. Na dúvida a etiqueta diz parecida.
  Quando a busca disse que nenhuma de Contagem serve, os cartões saem sem etiqueta, porque o alto da página já diz isso. A pergunta sai da função da tela, porque a dos outros órgãos tem uma cópia quente só, e a busca de fora precisa dela.
- Quando nenhuma compra serve de modelo, a página diz isso, com o botão Seguir sem modelo ao lado. Se uma de Contagem serve, a frase aponta para ela. "Que serve de modelo" só aparece na compra
  que é a mesma coisa que o pedido ou parecida, e com o documento.
- Os pedidos ao portal nacional passam pela mesma conexão, com a mesma pausa de 3 segundos entre eles, e a compra que já se sabe sem o documento, até 30 dias, não é aberta de novo.
