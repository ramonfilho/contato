## Sem tag, 28/12/2026 (branch perda-do-escrito-2026-12-28)

O que a pessoa escreve em Complete o pedido não se perde.

- O texto vai para o banco 2 segundos depois de a pessoa parar de escrever e ao sair da página (`rascunho_do_complemento`, migração 0072). Há um rascunho por pessoa e por compra.
- Ele volta em qualquer aparelho, só para quem escreveu, com a frase "ainda não foi confirmado", e some na mesma transação do envio aceito. A página recusada também guarda.
- Entre uma gravação e outra há pelo menos 10 segundos: são no máximo 6 por minuto por pessoa, mais uma ao sair. Com 120 pessoas escrevendo sem parar são 12 por segundo, e cada uma é uma chamada só à função do banco.
- A ordem das gravações é a hora em que cada uma chegou à porta da nuvem. A que ficou na fila não passa por cima da mais nova, nem volta depois da confirmação.
- A cópia da aba cobre a página que recarrega antes de a última gravação chegar ao banco.
- O envio com a sessão vencida leva à entrada e volta à mesma compra. Antes dava em Página não encontrada.
- O Registro de acesso diz que o acesso foi bloqueado ou a senha foi trocada, em vez de dizer que a compra andou.
- Quando outra pessoa confirmou o mesmo pedido, a página diz antes que confirmar troca o que ela gravou. Se a página abriu antes dessa confirmação, o primeiro Confirmar volta com a explicação e com o texto, e o segundo vale.
- Entre a troca do código e a migração 0072, a página abre, recusa e confirma. Só o rascunho espera a tabela.
