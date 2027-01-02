## Sem tag, 02/01/2027 (branch rodada-pagina-compras-2027-01-02)

**Na lista Compras, quem abriu o pedido vê Cancelar o pedido ao lado de Documentos.**

- A tela pergunta antes de cancelar. O pedido cancelado vai para o grupo Cancelados, no fim da lista, e os documentos dele ficam guardados.
- Quem pode cancelar continua em `pode_cancelar`, em `contato/troca_do_item.py`: só a conta que abriu, até a compra ficar pronta para publicar. O servidor confere de novo.
- O cancelamento não espera mais a migração 0077, porque grava só em `campo_da_compra`. O Editar pedido continua esperando.
- `na_lista`, em `contato/onde_parou.py`, ganhou o campo `cancela`. Tela e função do banco sobem juntas.
- No quadro Avisos, o botão é Continuar a compra e leva à etapa parada, pela mesma conta da lista (`continua_em`).
- Sua última compra é a última em que a pessoa mexeu, e não a última que ela abriu (`_mexeu_em` em `contato/compra_em_andamento.py`). Só leitura, sem migração.
- O quadro "Documento aprovado não muda sozinho" saiu da página do pedido, porque não pedia nada à pessoa. A página da compra continua a dizer, embaixo do dado que mudou, qual documento ficou com o valor antigo.
- No painel das etapas, a linha Pedido diz quais campos ficaram vazios (`seguiu_sem` em `contato/falta_no_pedido.py`), com o botão Completar o pedido, que abre a página do pedido no primeiro campo vazio (`#primeiro-vazio`, em `compra.js`). Na barra das 9 etapas, a mesma frase está na dica da etapa 1. O modelo não conta como campo vazio.
- O mapa de preços só conta como pronto depois da etapa dos preços (`e_rascunho` em `contato/documento_em_pdf.py`). A procura começa adiantada, e por isso ele aparecia antes.
- Falta preencher, Falta enviar e Falta papel ficam em cinza e sem símbolo.
- O quadro Avisos e a busca aparecem sempre, com qualquer número de compras. Sem nada a avisar, o quadro diz "Nenhum aviso agora.".
- O histórico diz quem trocou o endereço da entrega, o motivo ou a verba, quando, o que era e o que ficou (`trocas` em `contato/endereco_e_motivo.py`). Cada troca já era uma linha de `complemento_do_pedido`, e por isso aparecem também as de antes de hoje. Sem gravação nova e sem migração.
- O quadro Avisos diz quantas compras esperam pela pessoa, qual é a mais antiga e o botão "Continuar a compra", também quando ela chegou hoje (`da_espera` em `contato/avisos_da_compra.py`). "Nenhum aviso agora." só aparece quando nada espera. Há um espaço entre o quadro e a busca.
- No histórico, a troca da verba traz o nome junto do código, como na página do pedido (`com_o_nome` em `contato/verba_da_compra.py`). O código digitado sem os nomes da lei leva o nome do tipo de gasto.
- Novo pedido: a busca do item começa sozinha meio segundo depois que a pessoa para de digitar, com 3 letras ou mais. Enter e sair do campo continuam valendo na hora. A resposta de um texto que já mudou é descartada. Muda só o momento em que a busca começa.
- Novo pedido: "Abrir pedido" só aceita o clique com a secretaria escolhida. Sem ela, o botão diz "Escolha a secretaria".
- Lista Compras: o botão "Continuar a compra" cabe inteiro na coluna dele, que passou de 196 para 208 px.
- "Novo pedido" abre sempre vazio (`data-ui-abre-vazio` no formulário, e `rascunhoDaVez` em `interface.js`). O pedido começado e não aberto aparece em "Pedidos pela metade", no alto da lista Compras, com "Continuar" e "Eliminar". Os campos voltam só pelo "Continuar", ou quando a mesma página aparece de novo: recarregou, voltou pelo navegador, voltou com erro ou a sessão caiu. Abrir o pedido apaga o que estava guardado dele. "Sair" não apaga mais o pedido pela metade, que fica no computador da pessoa por 7 dias, e some quando outra pessoa entra no mesmo navegador.
