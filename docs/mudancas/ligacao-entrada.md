## Sem tag, 31/12/2026 (branch ligacao-entrada)

O que o sistema entrega a quem escreve o estudo técnico e o termo de referência (`contato/entrada_da_escrita.py`), e a chave única da escrita nova. São a segunda e a sexta peças da ligação, e servem às
duas versões do programa que escreve. Este ramo sai do `ligacao-contrato` e entra depois dele. Não tem migração.

- **A entrada.** O motivo, a forma da compra com a base legal, a fonte e a data de cada preço, o plano, a dotação, a compra parecida, as normas do dia do documento e as respostas já dadas chegam no molde em que as
  duas versões foram medidas. O nome da empresa que respondeu ao pedido de preço não vai.
- **O que falta** vai como VAZIO, para o documento perguntar. O que ninguém confirmou vai como sugestão, com a origem, e o conversor o mostra assim na tela.
- **O cargo de quem elabora** sai do cadastro. O programa antigo procurava num campo que o sistema nunca preenche, e continua assim enquanto a escrita nova estiver desligada.
- **O código da secretaria** acompanha o nome, porque o formato do termo se escolhe por ele.
- **Produto ou serviço.** O item sem código do Catálogo Federal vale pela natureza da dotação e, sem ela, pelo que a pessoa escreveu. É isso que diz que partes a lei pede no termo.
- **A norma do objeto** vai como sugestão, porque a tabela acha o objeto por palavra e às vezes erra.
- **A chave.** `escrita_da_compra` aceita desligada, sem_ia ou agente_redator, e nasce desligada. Desligada, a operação `documento.entrada` recusa, e nada mais muda.
