## Sem tag, 27/12/2026 (branch novo-pedido-2026-12-27)

Depois de Abrir pedido, a página Complete o pedido já vem preenchida com o endereço, o número e o prazo das entregas, a quantidade de cada tamanho, a linha do plano anual e a
dotação. Cada campo diz de onde a sugestão saiu, e os documentos leem tudo em compra.ler, na chave "pedido" (migrações 0062 e 0064).
- O documento do pedido virou o documento de formalização da demanda (Decisão 252), com o que pede o artigo 7 do Decreto Municipal 1.316/2024: o motivo, os itens, o valor que o plano anual prevê, a data, a prioridade, a ligação com outro pedido e o responsável. A página Complete o pedido já traz tudo preenchido.
- A portaria de nomeação entrou no cadastro da pessoa, na tela Usuários, junto do cargo e da matrícula (Decisão 276), e chega aos documentos por `quem_elabora` e `pessoas`.
- Achar a linha do plano e a dotação e escrever o motivo custa 0,8 centavo de dólar por pedido, em vez de 5.
- A linha do plano e a dotação saem como sugeridas, na tela e no documento, até alguém confirmar. A primeira linha é sempre da secretaria que pede e do assunto da compra. Sem ela, a sugestão é a compra fora do plano, e as linhas próximas ficam embaixo. O documento de um barco dizia que a compra estava na linha de um drone.
- O plano e a lei do orçamento são os do ano da assinatura, que é 90 dias depois do pedido.
- A página ganhou a parte O que muda o preço, com até três perguntas já respondidas (Decisão 318). Elas vêm de `contato/medidas_do_preco.py`, do pacote do redator, e chegam depois de a página abrir, sem empurrar o botão que está debaixo do mouse.
