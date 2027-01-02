## Sem tag, 02/01/2027 (branch troca-da-sugestao-2027-01-02)

- A operação `pedido.sugestoes` da função do banco (`contato/sugestao_e_escolha.py`) diz, em cada linha do Novo pedido, os itens que a IA sugeriu em ordem, o que a pessoa escolheu e a posição dele.
- Ela só lê. A sugestão e a escolha já ficavam gravadas em `resposta_guardada_do_modelo`, `item_do_pedido` e `troca_do_item`. Nenhuma tabela, coluna, gravação nem tela muda.
- Limite: quando a IA não respondeu, a lista do programa que apareceu não fica guardada, e a linha sai com esse aviso.
- Testes: `tests/test_sugestao_e_escolha.py`.
