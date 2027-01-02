## Sem tag, 02/01/2027 (branch telas-do-pedido-2027-01-02)

**Quem avança com a página do pedido aberta desde antes dos preços vê, pelo nome, o que não foi gravado.**

- O caso: a pessoa deixa a página aberta na etapa 1, a compra chega aos preços por outra aba ou por outra pessoa, e ela clica em Avançar. O endereço, o motivo e o que ainda estava vazio são gravados, como na página de hoje nessa etapa.
- A data, as entregas, o prazo, os tamanhos, o plano, a verba e a compra que serve de modelo não mudam mais ali. Os que ela escreveu diferente do que vale aparecem num aviso no alto da página, com o que ela escreveu (`_que_nao_mudam_mais` e `_aviso_do_que_nao_mudou`, em `contato/tela_do_complemento.py`).
- Sem nada diferente, a página segue adiante, sem aviso. Só a tela muda, sem migração.

**No Responsável pelo pedido, quem abriu o pedido aparece na lista, mesmo sendo de outro setor.**

- Antes a lista trazia só as pessoas da secretaria que pede. Agora entra também quem abriu este pedido, e mais ninguém de fora (`quem_pode_pedir`, em `contato/responsavel_do_pedido.py`). O servidor confere de novo ao gravar.
- O cargo e a matrícula de quem é de outro setor só vão para o cadastro quando quem escreve é do setor de compras. Nos outros casos valem só para esta compra.
- Quando nenhum nome é achado, Cadastrar uma pessoa fica à vista embaixo do aviso, para quem pode cadastrar (`data-ui-sempre`, em `contato/tela_estatica/interface.js`). Sair do campo não a escolhe.
- Muda uma consulta, sem migração. Tela e função do banco sobem juntas.

**O campo que a pessoa esvaziou continua vazio nas etapas seguintes.**

- O caso é o da compra 755: a pessoa tirava a verba, seguia sem ela, e a sugestão do sistema voltava marcada. Quem segue sem a verba gravava a sugestão junto, e a leitura seguinte a punha de volta.
- A sugestão só entra em campo em que ninguém mexeu (`_ela_deixou_vazio`, em `contato/complemento_do_pedido.py`). Vale para a verba e para o endereço, também quando a IA responde depois e quando o item do pedido muda.
- Nenhuma destas fica marcada, a verba que saiu vem primeiro entre as opções, e a palavra Sugestão sai do título.
- As compras que já gravaram a sugestão junto também se leem vazias (`_verba_esvaziada`).
- O Histórico diz quem tirou a verba ou o endereço, o que era, e que ficou sem preencher, mesmo quando o que saiu era a sugestão (`trocas`, em `contato/endereco_e_motivo.py`). Sem migração.

**A faixa do alto volta a dizer que há outro item, e o Continuar a compra volta a dizer que o endereço e o motivo foram guardados.**

- Com dois itens e nome comprido, o corte caía no primeiro e escondia o segundo. Agora a faixa termina em "e mais 1" (`nome_curto`, em `contato/tela_da_compra.py`). Com três ou mais, o número conta todos os que o corte escondeu.
- Depois dos preços, quem muda o endereço ou o motivo e clica em Continuar a compra vê "Endereço e motivo guardados." na página aonde o botão leva: documento, preços, liberações, publicar ou a da compra. Sem mudança, não há aviso.

**O endereço ou o motivo apagado que volta dos preços em diante aparece em destaque.**

- O primeiro clique em Continuar a compra já rolava até o campo, mas só uma linha cinza dizia que ele tinha voltado. Agora o campo ganha contorno azul, o aviso sai escuro e em negrito, e o cursor fica nele (`compra.js` e `compra.css`). O contorno sai quando a pessoa mexe no campo.
- O comportamento é o mesmo: o campo volta, e o segundo clique segue.

**A página só de leitura cabe no celular, e a página do pedido abre mesmo sem entrega gravada.**

- No celular, o código da verba não quebrava a linha e empurrava a página da compra pronta para fora da janela. Agora ele quebra (`compra.css`).
- Com a verba gravada antes da entrega, a página do pedido caía com erro. Agora ela abre com a entrega em branco (`_a_entrega`, em `contato/tela_do_complemento.py`). O sistema não sugere o endereço nesse caso.

**O "e mais 1" da faixa do alto conta também quando a quantidade do primeiro item ocupa o resto da linha.**

- Na compra 742 o texto do primeiro item terminava no limite, e a quantidade dele escondia o segundo sem aviso. Agora a faixa só dispensa o "e mais 1" quando alguma palavra do segundo item aparece (`nome_curto`, em `contato/tela_da_compra.py`).
