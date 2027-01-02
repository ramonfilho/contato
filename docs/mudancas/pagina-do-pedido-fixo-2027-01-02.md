# Página do pedido, consertos de 02/01/2027

## O texto escrito à mão depois de Editar pedido

- Alguém escreveu "20000 unidades de papel" no motivo, mudou o pedido para 15.000, e nada avisou. O sistema só reconhecia o nome inteiro do item no texto.
- Agora o sistema não procura adivinhar o que o texto cita. Depois de qualquer edição, aparece embaixo do texto uma linha cinza: "O pedido mudou. Confira se este texto ainda está certo."
- Ela vale para o motivo, para a linha de Outro motivo, para o motivo da forma da compra e para a frase de seguir sem estudo técnico. A página não tem um texto de justificativa da data, só o dia.
- A linha some quando a pessoa mexe no texto ou clica em Está certo. Avançar com o mesmo texto não responde por ela. Na frase de seguir sem estudo técnico, o clique é o Mandar para aprovação.
- A frase pronta do sistema se refaz com os números novos, e não mostra a linha.
- Não há migração. Os textos de antes ficam no `corte` da edição, em `troca_do_item`. O clique fica em `campo_da_compra`, pela operação `compra.texto_certo`.

## A segunda conferência no site

- A compra modelo marcada fica no rascunho, como os outros campos, e volta marcada. O item novo no pedido pede outra escolha.
- A compra modelo que a pergunta cita fica em vermelho com os outros campos vazios.
- A demanda com número comprido, como 999999/2027, recebe a frase de que não está no plano.
- Quem apaga o motivo e avança vê a frase pronta voltar ao campo, com uma linha cinza, e avança no clique seguinte.
- O link clicado logo depois de Guardar as mudanças, antes de o envio sair, não o cancela mais. A linha eliminada que ficou gravada na conferência não se repetiu no Mac.

Prova: `tests/test_troca_do_item.py`, `tests/test_demanda_no_plano.py`, e as páginas abertas no motor do Safari, antes e depois de cada conserto.

## O botão de baixar o PDF (02/01/2027, às 13:55)

- Com campo vazio, a página do pedido não tem botão de baixar. No lugar dele está "Completar o pedido", que leva ao primeiro campo vazio. A compra que serve de modelo não conta. Com os campos cheios e ainda não gravados, ele leva ao botão Avançar.
- Um campo esvaziado com a página aberta troca um botão pelo outro na hora.
- O clique em qualquer botão de baixar documento da compra pede `na_tela=1`. Quando o papel não sai, o servidor responde 409 com a frase do que falta e o link, e a página mostra os dois (`_nao_saiu`, em `contato/baixar_documentos.py`).
- "PDF baixado." só aparece depois que chega um PDF. Uma página no lugar do arquivo não é mais salva, em botão nenhum (`baixa`, em `contato/tela_estatica/interface.js`).
- Da pesquisa de preços em diante, os tamanhos por confirmar não prendem o PDF do pedido, porque a página não os pergunta mais. Eles saem marcados no papel.
- O setor de compras que abriu a compra sem dizer quem pede também espera esse campo para ter o PDF.

Prova: `tests/test_papel_so_sai_completo.py`, e a página aberta no motor do Safari com o pedido completo, incompleto e sem modelo, com o arquivo baixado.
