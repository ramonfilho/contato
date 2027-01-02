## Sem tag, 02/01/2027 (branch pagina-do-pedido-fixo-2027-01-02)

### O texto escrito à mão depois de Editar pedido

- Alguém escreveu "20000 unidades de papel" no motivo, mudou o pedido para 15.000, e nada avisou. O sistema só reconhecia o nome inteiro do item no texto.
- Agora o sistema não procura adivinhar o que o texto cita. Depois de qualquer edição, aparece embaixo do texto uma linha cinza: "O pedido mudou. Confira se este texto ainda está certo."
- Ela vale para o motivo, para a linha de Outro motivo, para o motivo da forma da compra e para a frase de seguir sem estudo técnico. A página não tem um texto de justificativa da data, só o dia.
- A linha some quando a pessoa mexe no texto ou clica em Está certo. Avançar com o mesmo texto não responde por ela. Na frase de seguir sem estudo técnico, o clique é o Mandar para aprovação.
- A frase pronta do sistema se refaz com os números novos, e não mostra a linha.
- Não há migração. Os textos de antes ficam no `corte` da edição, em `troca_do_item`. O clique fica em `campo_da_compra`, pela operação `compra.texto_certo`.

### A segunda conferência no site

- A compra modelo marcada fica no rascunho, como os outros campos, e volta marcada. O item novo no pedido pede outra escolha.
- A compra modelo que a pergunta cita fica em vermelho com os outros campos vazios.
- A demanda com número comprido, como 999999/2027, recebe a frase de que não está no plano.
- Quem apaga o motivo e avança vê a frase pronta voltar ao campo, com uma linha cinza, e avança no clique seguinte.
- O link clicado logo depois de Guardar as mudanças, antes de o envio sair, não o cancela mais. A linha eliminada que ficou gravada na conferência não se repetiu no Mac.

Prova: `tests/test_troca_do_item.py`, `tests/test_demanda_no_plano.py`, e as páginas abertas no motor do Safari, antes e depois de cada conserto.

### O botão de baixar o PDF (02/01/2027, às 13:55)

- Com campo vazio, a página do pedido não tem botão de baixar. No lugar dele está "Completar o pedido", que leva ao primeiro campo vazio. A compra que serve de modelo não conta. Com os campos cheios e ainda não gravados, ele leva ao botão Avançar.
- Um campo esvaziado com a página aberta troca um botão pelo outro na hora.
- O clique em qualquer botão de baixar documento da compra pede `na_tela=1`. Quando o papel não sai, o servidor responde 409 com a frase do que falta e o link, e a página mostra os dois (`_nao_saiu`, em `contato/baixar_documentos.py`).
- "PDF baixado." só aparece depois que chega um PDF. Uma página no lugar do arquivo não é mais salva, em botão nenhum (`baixa`, em `contato/tela_estatica/interface.js`).
- O setor de compras que abriu a compra sem dizer quem pede também espera esse campo para ter o PDF.

Prova: `tests/test_papel_so_sai_completo.py`, e a página aberta no motor do Safari com o pedido completo, incompleto e sem modelo, com o arquivo baixado.

### A página do pedido depois da etapa 1 (02/01/2027, às 14:15)

- "Atenção, preencha as partes abaixo para completar o pedido." só aparece com campo vazio que ainda se preenche nesta página. A verba que só se lê aqui não a acende.
- "Avançar para a próxima etapa" fica só na etapa 1. Depois dela o botão é "Continuar a compra": ele guarda o que a pessoa mudou e leva ao mesmo lugar do botão da lista Compras (`continuar_a_compra`, em `contato/tela_da_compra.py`).

Prova: `tests/test_papel_so_sai_completo.py`, e a página aberta no motor do Safari nas etapas 2 a 9, com pedido completo, sem o endereço e sem a verba.

### Os tamanhos, e o campo apagado depois dos preços (02/01/2027, às 14:25)

- Enquanto o pedido ainda muda, cada divisão em tamanhos, cores ou modelos pede o clique "Confirmo estes tamanhos". Sem ele, "Tamanhos" conta como campo vazio: entra na pergunta do Avançar, na etapa 1 e no botão do PDF (`_sem_os_tamanhos`, em `contato/falta_no_pedido.py`).
- Mudar a quantidade do item pede o clique de novo, também no rascunho.
- Dos preços em diante, quem seguiu sem confirmar tem no papel "Tamanhos informados pela secretaria", com o que ela escreveu, sem marca de falta. A sugestão do sistema em que ninguém mexeu não sai no papel (`tamanhos_no_papel`, em `contato/complemento_do_pedido.py`).
- Dos preços em diante, o endereço ou o motivo apagado volta ao campo com o que estava gravado, e uma linha cinza diz isso antes de a pessoa seguir (`oDeAntes`, em `contato/tela_estatica/compra.js`).
- Não há migração.

Prova: `tests/test_papel_so_sai_completo.py`, `tests/test_complemento_do_pedido.py`, e as páginas abertas no motor do Safari, com o PDF baixado e lido.
