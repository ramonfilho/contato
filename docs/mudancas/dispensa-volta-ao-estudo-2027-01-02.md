## Sem tag, 02/01/2027 (branch dispensa-volta-ao-estudo-2027-01-02)

**A dispensa por valor com o total acima do limite não sai (Decisão 418, Ramon, 02/01/2027: "418 - dispensa acima do valor de dispensa não sai. A pessoa pode estar distraída e documento sair errado. Tem que ter algum bloqueio.").**

- A dispensa por valor fica apagada na lista das formas, com o total e o limite, e o servidor recusa quem tenta gravá-la (`por_que_nao_cabe` em `contato/forma_da_compra.py` e `mudar_a_forma` em `contato/compra_em_andamento.py`).
- A compra que já está como dispensa e passou do limite é lida como parada no estudo técnico, em qualquer etapa antes dos números gravados (`_barra_a_dispensa`). Nada dela é montado, enviado, aprovado ou baixado em PDF, também por endereço direto, aba antiga ou compra antiga.
- A volta fica gravada quando o setor de compras fecha os preços, quando o tipo ou a planilha da obra muda, e na primeira tentativa de andar (`_volta_para_trocar`).
- Os preços, os documentos e as aprovações ficam guardados, e a compra segue quando a pessoa escolhe outra forma.
- O item fora do Catálogo Federal com menos de três preços só conta no bloqueio depois que o setor de compras fecha o valor.
- Emergência, fornecedor único e ata não têm esse limite.
- Saíram a regra de confirmar a dispensa de novo e o aviso "O valor passou do limite" do quadro Forma da compra. O campo `total_da_dispensa` não é mais lido.
- Nenhuma tabela, coluna ou migração nova.
- Na etapa 7 da compra sem disputa, a tela diz o nome do documento dela, como "O aviso da dispensa", no lugar de "O edital" (`o_edital` em `contato/etapas_da_compra.py`).
- Na requisição da compra sem estudo, o motivo do pedido sai uma vez só (`sem_o_motivo` em `contato/estudo_dispensado.py`). O texto aprovado não muda.
- Em O que completa o pedido, "Falta confirmar" fica cinza e sem símbolo.
