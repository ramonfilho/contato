## Sem tag, 02/01/2027 (branch pagina-do-pedido-2027-01-02)

- **Uma página só para o pedido.** "Documento do pedido" e "Complete o pedido" viraram a mesma, em `/completar`, com os campos abertos. Ela aparece quando o pedido abre e no clique da etapa 1. O endereço antigo do documento leva a ela.
- **A compra fica na etapa 1** até a pessoa avançar. A 1 só fica verde com o obrigatório preenchido: responsável com cargo e matrícula, motivo, data, endereço, entrega, plano anual e verba (`contato/falta_no_pedido.py`).
- **Avançar com campo vazio** abre a pergunta com o nome de cada um. "Não, preencher" leva ao primeiro e pinta todos de vermelho. "Sim, seguir" guarda o que está preenchido, e a etapa 1 segue sem o verde.
- **O modelo é o último campo.** Quem escolhe ali pula a página da etapa 2.
- **Editar pedido** abre os itens e as quantidades, na página da troca do item.
- O PDF continua com todas as partes, e só sai completo.
- O botão Editar pedido volta aos itens: muda item, quantidade e unidade, tira linha e põe linha. Migração 0078: coluna `item_do_pedido.saiu_em`. A linha tirada não é apagada.
