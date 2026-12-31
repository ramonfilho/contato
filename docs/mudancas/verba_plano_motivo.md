## Sem tag, 31/12/2026 (branch verba_plano_motivo)

**A verba, a linha do plano anual e o motivo da compra dizem só o que tem fonte, e o que falta vira pergunta.**

- O motivo da compra não passa mais por modelo. Ele traz só o que o pedido disse, e a página pergunta para que a coisa serve e o que aconteceu para precisar agora. Quem não responde segue, e o documento do pedido mostra a falta e não sai em PDF.
- A verba que não está na lei do orçamento do banco não é mais sugerida, mesmo que uma compra antiga a tenha usado. O crédito aberto depois da lei não está no sistema, e a pessoa escreve o código.
- A lei sozinha não sugere a verba da folha de pagamento nem a de pessoa física. A compra antiga que as usou continua trazendo as duas, e o aluguel de imóvel e o benefício do servidor também.
- O aviso de que a lei do ano da compra ainda não está no sistema continua na tela depois que o modelo responde (`aviso_da_lei`).
- Quando a secretaria tem mais de uma linha do plano que pode servir, todas aparecem, com o valor e a data, e nenhuma vem marcada. Antes o sistema pegava sozinho a de maior valor.
- Quando só outra secretaria tem linha com o assunto, a linha dela aparece com o nome da dona e um aviso, nunca em primeiro e nunca marcada. Ela pode ser escolhida, e o documento diz de quem ela é.
- Quem não sabe qual é a linha confirma o resto do pedido e segue. A linha fica por confirmar na página da compra.
- O documento diz quando o plano do ano da compra ainda não está no sistema, e de que ano é a linha.
- Sem migração. O valor gravado do plano ganhou `a_escolher`, `de_outra` e `falta_o_plano_de`, e o do motivo ganhou `falta_o_porque`.
