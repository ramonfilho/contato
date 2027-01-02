## Sem tag, 02/01/2027 (branch troca-do-item)

**Trocar o item, cancelar o pedido e o aviso de quando a IA não responde.**

- A secretaria troca o item de um pedido aberto até a aprovação do estudo técnico. O que dependia do item de antes é refeito, e a página diz o que mudou.
- Compra sem estudo técnico: a troca vale até a justificativa ser aceita. Na emergência, até a compra passar aos preços.
- Só a conta que abriu o pedido o cancela, até o Pronto para publicar. O pedido cancelado continua na lista.
- No Novo pedido, quando a IA não responde, a linha diz por quê, o primeiro item do programa vem marcado e o botão Tentar de novo espera o tempo certo. O modelo e a pergunta a ele não mudam.
- Migração 0077: tabela `troca_do_item` e coluna `item_do_pedido.sem_ia`.
