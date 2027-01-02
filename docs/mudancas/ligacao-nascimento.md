## Sem tag, 31/12/2026 (branch ligacao-nascimento)

O estudo técnico e o termo de referência nascem sozinhos, e o texto acompanha o que muda na compra (`contato/nascimento_do_documento.py`). É a terceira peça da ligação do programa que escreve com o
sistema, e serve às duas versões dele. Este ramo sai do `ligacao-contrato` e entra depois dele. Não tem migração.

- **Uma conta só.** `nascer` roda no fim de cada gravação que move a compra: andar, mudar a forma, mudar o tipo, terminar os preços, escolher o modelo e confirmar o pedido.
- **Quando nasce.** O estudo, com o modelo e os preços prontos. O termo, quando a compra entra na etapa dele. Em obra, nenhum dos dois.
- **Reserva.** O que não nasceu na hora nasce quando a secretaria abre a página do documento, por `documento.retomar`. Sem os preços, a página espera 2 minutos depois da escolha do modelo.
- **Uma vez só.** A ficha da compra guarda com que dados o texto foi pedido. Com os mesmos dados, o segundo clique ou a segunda pessoa não abre outra versão.
- **O texto da pessoa.** A parte corrigida à mão entra pronta na versão nova, com o nome de quem a corrigiu. Se a versão nova não tem aquela parte, `documento.ler` a devolve em `reescrito`, com o motivo.
- **A forma muda.** O termo enviado ou aprovado volta à secretaria, reescrito e com o motivo, e depois passa pela requisição, que também diz a forma. O estudo que espera a aprovação volta do mesmo jeito.
- **O pedido** não muda enquanto o estudo está com quem aprova.
- **A falha** no nascimento desfaz só o nascimento, e o que a pessoa gravou fica. O texto com dado velho não é enviado.
- **Quem chama quem escreve.** A operação devolve o documento em `escrever`, e a `Fonte` da tela o manda escrever, sem a página saber.
- **Desligado.** A chave é a mesma do contrato. Sem ela, nada nasce e as respostas são as de hoje, e um teste prova isso.
