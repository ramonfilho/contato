## Sem tag, 28/12/2026 (branch lei-no-redator-2026-12-28)

A lei da compra chega ao estudo e ao termo, atrás da chave `CONTATO_REDATOR_LEI_DA_COMPRA`, que nasce desligada (Decisão 335). Não muda o banco além da migração do pacote 486, que passa a ser a 0078.

- `contato/lei_da_compra.py`: guarda a lista da lei de cada compra, entrega a cada parte do documento só as obrigações dela, e confere por programa se cada obrigação certa ficou com o artigo citado. A que ninguém escreveu entra no termo por uma frase fixa com o trecho literal.
- `contato/lambdas/redator.py`: a confirmação do pedido chama a consulta numa rodada só dela. Um fato que muda pede outra, e o documento nunca espera. O que falhar fica no registro, na linha `lei_da_compra`.
- `contato/tela_do_documento.py`: as regras que dependem de um fato que o pedido não diz aparecem na lista "Regras da lei para você conferir", com o artigo, e não entram no texto.
- `contato/redator_leitura_forte.py`: com a lista na mão, a leitura forte recebe a lista no lugar do texto grande da lei.
- Medida em duas compras que não serviram de ajuste, pela assinatura: nos coletes balísticos, 0 de 9 obrigações certas estavam no documento com o artigo, e agora são 9 de 9. No gás de cozinha, eram 0 de 19, e agora são 19 de 19, com 3 pela frase fixa.
