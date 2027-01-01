## Sem tag, 31/12/2026 (branch demanda-no-plano)

**A pergunta do plano anual chega respondida, pelo número da demanda, e a sugestão da verba passa ao Sonnet 5.6.**

- Em cima do ramo `verba-em-campo-unico`, já com a fonte do dinheiro que só sai da lista oficial.
- Complete o pedido pede o número da demanda (DFD), o papel em que a secretaria pede para a compra entrar no plano anual. A página acha o item na lista da secretaria, sem modelo e sem ir ao servidor, e pergunta "Está no plano anual de 2026, no item 458?", com o texto do plano, o valor previsto e o sim já marcado. O botão Confirmar e seguir confirma.
- O ano escrito nunca se perde: 517/2026, 517 2026, 517.2026 e 517 de 2026 são a mesma demanda, e a de 2027 não entra no lugar dela. O ponto de milhar (1.541/2026) é lido, e dois números no campo não acham nada, com o aviso na página.
- O mapa da demanda para o item (`contato/dados/demandas_do_plano.json`) sai do PDF que a prefeitura publica, com `scripts/mapa_das_demandas.py`. São 570 demandas de 2026 e 510 de 2027, só com números. Só vale o item que no banco é da mesma secretaria e tem o mesmo valor do PDF.
- Quem não tem o número clica em Não tenho o número. O modelo (Sonnet 5.6, esforço baixo) lê só os itens da secretaria, enquanto a pessoa segue preenchendo, e o programa confere o item, o trecho e a secretaria. Na dúvida, ou quando ele diz que não está, a pergunta fica em branco e a página não mostra item provável. Ele não é perguntado duas vezes na mesma compra.
- O não mostra o aviso da aprovação do secretário de Planejamento (Decreto 1.316/2024, artigo 14).
- O documento do pedido, o estudo técnico e a requisição dizem o item, a demanda, o trecho e o valor previsto. O número que não está entre as demandas da secretaria não vai a papel nenhum.
- A verba é sugerida pelo Sonnet 5.6. O modelo de cada pergunta se troca nas variáveis `COMPLEMENTO_MODELO_DA_VERBA` e `COMPLEMENTO_MODELO_DO_PLANO` da função da tela, e o nome que não está em `contato/precos_modelo.json` não vale.
- Com duas verbas ou mais, o código digitado com erro dentro do documento é recusado, como já era com uma só (`contato/dotacao_da_compra.py`, `do_texto`).
- Sem migração. A tela e a função do banco sobem juntas. Quando a prefeitura atualizar o plano, rode `scripts/mapa_das_demandas.py` de novo: até lá, o item que mudou de número ou de valor deixa de ser achado, e nunca aponta para o errado quando o valor mudou.
