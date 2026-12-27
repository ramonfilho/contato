## Sem tag, 26/12/2026 (branch consertos-do-roteiro-2026-12-26)

O que o uso de verdade das telas Novo pedido, Compras parecidas e Início mostrou em 26/12/2026, mais cinco decisões que esperavam a tela Novo pedido mudar.

- A secretaria que pede: a pessoa digita "Educação", "educacao" ou "educ", e a secretaria já fica escolhida. Se mais de uma tem o nome digitado, a lista mostra quais, e a pessoa escolhe.
  O campo é o `<select>` de sempre com a lista que abre do `tela.js` (`emLista`), e vale para outra tela com `data-em-lista` e `data-digita`.
- A letra da tabela do pedido e das listas que abrem tem 16 pontos, a do resto da página. Antes os campos tinham 13. O texto comprido quebra em linhas em vez de cortar, no campo da
  pessoa e no item do catálogo. Em janela estreita, cada linha vira um bloco, com o item na largura inteira.
- A coluna Trocar por outro item sai. Embaixo do item entra Não é este item? Procurar outro, com o campo, o botão Procurar e a frase Item trocado. Sair do campo não troca nada, e Enter procura.
  A procura que não acha nada diz isso, e o item de antes continua. O nome escrito e não procurado faz o Abrir pedido procurar e pedir para conferir, em vez de gravar o item velho.
- A frase da espera: ela nasceu escrita sem o Um (`FRASES_DA_ESPERA`, 23/12/2026), copiada da frase ditada na decisão, e um teste a segurava assim. As duas buscas passam a começar por
  `UM_MOMENTO`.
- Nas compras parecidas, na lista e no Trocar, Continuar com esta fica ao lado de Abrir esta compra. É o mesmo botão: com a compra aberta, ele vai para o fim dela.
- O Início não lista mais as secretarias.
- Decisão 258: cada item tem a unidade, numa lista que já vem em unidade. Sem conversão. A lista fica em `UNIDADES_DO_PEDIDO` (`contato/tela_visual.py`).
- Decisão 69: o que o Catálogo Federal não tem segue com o texto da secretaria. A tela avisa quando a busca não acha nada. Quando ela acha só coisa errada, quem sabe é a pessoa, e a última
  opção da lista é Nenhum destes.
- Decisão 264: o texto com CPF mostra um aviso em cima do pedido e na linha, e não segura ninguém. A regra é a de `contato/porta_do_cpf.py`, e quem a aplica é o servidor.
- Decisão 259: o formulário Abrir processo sai, com a operação `processo.abrir_pela_tela`. O Início e a lista das compras apontam para Novo pedido.
- Decisão 267: a página abre com 5 linhas, e o botão Mais uma linha vai até 50.
- A quantidade 1.000 vale mil. O ponto do milhar era lido como vírgula, e o pedido de 1.000 abria com 1, sem aviso, também no que já estava no ar. A regra mora em `_valor`
  (`contato/tela_do_piloto.py`), por onde passam os três campos de número das telas: a quantidade e os dois valores do filtro do plano anual. No título, 1.5 passa a sair 1,5.
- A linha sem quantidade, ou com a quantidade em letras, para na própria página, com o cursor no campo e a frase. Antes ela ia ao servidor, e a página voltava sem dizer a linha e procurando
  de novo o item de todas: 9 segundos com 50 linhas. Quando é o servidor que recusa, a frase diz a linha.
- O campo que o navegador mostra ao recusar o envio para embaixo da barra do alto, também no motor do Chrome.
- Banco: migração 0056 (a coluna `unidade` em `item_do_pedido`, e o item do catálogo inteiro ou nenhum). A 0054 e a 0055 são da PR 431. Entre o código novo e a migração, Abrir pedido diz que o
  sistema está sendo atualizado e não grava nada.
- O que vai à busca e ao modelo das compras parecidas não muda: o texto do pedido continua sendo só o que a pessoa escreveu, sem a unidade. A consulta de cada linha é a mesma, uma por linha.
- Para voltar atrás, desfazer só o código: o arquivo da migração 0056 fica.
- Testes: `tests/test_pedido_pelo_catalogo.py`, `tests/test_processos_da_tela.py` e, no Chromium e no WebKit sem janela, `tests/test_pedido_no_navegador.py`,
  `tests/test_telas_sem_corte_no_navegador.py` e `tests/test_espera_no_navegador.py`.
