## Sem tag, 02/01/2027 (branch consulta-conserto-2027-01-02)

- Conserto dos seis defeitos que a conferência achou na consulta às intenções de registro de preços, os avisos de compra de outros órgãos.
- A cópia relê todas as intenções no prazo uma vez por dia útil. Ela não adivinha mais o que mudou pelo título e pelo valor.
- Os itens guardados só saem quando os novos chegam inteiros. Queda, erro 404, resposta vazia ou página repetida conta como não lida: fica o que havia, com a data da última leitura boa, e ela é tentada de novo no dia seguinte. Três seguidas sem leitura são o governo fora do ar: a rodada para, a data não anda, e a chamada seguinte do relógio tenta de novo no mesmo dia.
- Uma linha fora do formato, ou repetida, não derruba mais a cópia do dia.
- A cópia leva uns 12 minutos. Às 5 horas ela tem 5 minutos, e às 7 horas, com os pagamentos já lidos, ela acaba (`contato/lambdas/compras_leitor.py`).
- Com intenção sem leitura, a página não diz que nenhum órgão compra o item. Ela diz quantas ficaram sem leitura. O item sem código no Catálogo Federal é dito na tela, no estudo e na justificativa.
- Com o estudo na secretaria, a página compara a resposta com a cópia de agora. Compra nova, prazo, quantidade, lugar da entrega ou saída da lista aparecem em "Mudou depois da resposta", e a resposta é pedida de novo. O estudo enviado não muda.
- O estudo e a justificativa trazem a data da resposta e a data da cópia, cada uma com o seu nome, e dizem quando a cópia mais nova tinha falhado. Em Entrar, dizem que o pedido ainda é feito pela secretaria no Compras.gov.br. O estudo enviado sem resposta diz que ela falta.
- O botão de enviar o estudo, e o de mandar a justificativa de seguir sem ele, perguntam "Campo Compra de outro órgão não preenchido, deseja seguir sem preencher?" quando falta a resposta.
- Ninguém responde por um órgão que não viu: a resposta dada numa página velha não é gravada, e a página mostra a lista de agora (`lista_vista` em `intencoes.responder`).
- Cada resposta aparece no Histórico da compra, com quem respondeu.
- Migração 0082, separada da 0081: `lida_em` e `tentada_em` na cópia, e `sem_leitura` na consulta da compra. Saem `valor` e `titulo` da cópia, que ninguém usa mais. Para desfazer: `scripts/desfaz_o_banco_ate_a_0081.sql`.
- Primeira carga, à mão: `{"op": "intencoes.copiar"}` na função `carga-mapa-compras-leitor`, repetida até a resposta trazer `"completo": true`.
- Testes em `tests/test_intencoes_de_registro.py`, um para cada defeito, com o exemplo da conferência, e em `tests/test_intencoes_no_banco.py`.
