## Sem tag, 02/01/2027 (branch troca-do-item)

**Trocar o item, cancelar o pedido e o aviso de quando a IA não responde.**

- A secretaria troca o item de um pedido aberto até a aprovação do estudo técnico. O que dependia do item de antes é refeito, e a página diz o que mudou.
- Compra sem estudo técnico: a troca vale até a justificativa ser aceita. Na emergência, até a compra passar aos preços.
- Só a conta que abriu o pedido o cancela, até o Pronto para publicar. O pedido cancelado continua na lista.
- No Novo pedido, quando a IA não responde, a linha diz por quê, o primeiro item do programa vem marcado e o botão Tentar de novo espera o tempo certo. O modelo e a pergunta a ele não mudam.
- Migração 0077: tabela `troca_do_item` e coluna `item_do_pedido.sem_ia`.
- O que a pessoa escreveu não some com a troca. O motivo, o endereço e a verba que ela digitou e não confirmou ficam nos campos. Os tamanhos do item que mudou, a resposta do plano anual e o motivo que cita o item de antes aparecem ao lado, inteiros. A frase de seguir sem estudo fica, e a pessoa a confere antes de mandar. As correções que ela fez no estudo de antes ficam à vista na página da compra.
- Para tirar do ar: `scripts/desfaz_o_banco_ate_a_0076.sql` roda antes de o código de antes voltar. Ele guarda numa cópia o que era do item de antes, para o estudo antigo não valer para o item novo.
