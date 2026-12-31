## Sem tag, 31/12/2026 (branch consertos-do-qa)

Os defeitos que o teste de ponta a ponta de 31/12/2026 achou no ar e que nenhum outro pacote consertava. Cada um tem teste em `tests/test_consertos_do_qa.py`, que falha sem o conserto. Não há migração.

- **A dotação volta a ser sugerida.** A lei do orçamento nunca tinha sido carregada no banco do ar. A publicação passa a carregá-la sozinha (`scripts/aws/carrega_o_orcamento.py`, passo novo em `publica.yml`), e
  a segunda vez acaba na primeira chamada. No Mac, com a cópia das compras de Contagem, a carga gravou 1.305 dotações e leu 742 compras em 15 chamadas e 17,7 segundos. O pedido aberto antes dela recebe a
  sugestão que faltou quando alguém o abre de novo, e o que a pessoa confirmou não muda.
- **"Arroz branco tipo 1 pacote de 5 kg" não vira mais arroz integral.** A instrução dada ao modelo estava certa. O que faltava era a base das compras do país por item: ninguém chamava o programa que a traz, e o
  endereço do arquivo do governo estava errado, com a resposta "não existe" lida como mês não publicado. A chegada diária dos preços passa a trazer os três últimos meses e os que nunca entraram, por até 30
  minutos por noite. Os itens novos vão em levas de 5 mil, porque o primeiro mês levou 24,6 segundos numa gravação só no Mac e a função do banco tem 30. Agora a pior gravação leva 5,2 segundos. São 42 meses,
  em 14 minutos no Mac e 440 MB no banco. O item guardado antes de a base ficar completa deixa de valer. Em 120 pedidos de provas já gastas, o item certo está entre os 20 que o modelo lê em 100 com a base
  e em 76 sem ela.
- **Complete o pedido, na espera.** Abrir e confirmar liam os 350 mil itens do Catálogo Federal (240 MB) só para saber quais assuntos do plano são material e quais são serviço. Os nomes passam a vir num arquivo do
  pacote (`contato/dados/tipos_do_catalogo.json`), com o mesmo resultado nas 290 classes do plano, e confirmar não monta mais a página que ia jogar fora. A leitura foi de uns 30 mil blocos do banco para uns 800.
  O tempo no ar ainda precisa ser medido depois da publicação.
- **Obra.** A página dos preços diz que o valor da obra sai das tabelas oficiais (art. 23, § 2º, da Lei 14.133 e Decreto municipal 902/2023), e o Pronto para publicar pede o número da concorrência ou do pregão, e o nome do
  agente de contratação ou do pregoeiro. O sistema ainda não busca o preço nessas tabelas.
- **O pedido de preço à empresa** diz o endereço de entrega confirmado e o que muda o preço, e fala de serviço, sem frete, quando é serviço.
- **O documento do pedido** diz o valor da compra depois que a pesquisa de preços fecha.
- **Quem volta ao Complete o pedido depois do estudo aprovado** lê na hora que os dados não mudam mais, em vez de preencher e ser recusado no fim.
- **Detalhes:** o histórico não mostra mais `ultima_parte_aprovada`, a dotação vazia não diz mais "Sugerida", e o pedido que mantém o site acordado não vai mais para `/iniciono-ar`, que respondia 404.
