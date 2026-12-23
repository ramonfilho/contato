## Sem tag, 23/12/2026 (branch outros-orgaos-mais-proximas-2026-12-23)

- Na página das compras parecidas, quando o modelo recusa todas as compras de outros órgãos, as 3 primeiras da busca aparecem com o aviso de
  que são só as mais próximas, e nenhuma vem selecionada (Decisão 147).
- Ao mostrar os cartões de outros órgãos, a tela pede à função deles que comece a baixar o texto das 3 (Decisão 149, forma A), pela função
  nova `disparar` de `contato/nuvem.py`, que não espera o resultado.
- A página passa a ler a resposta atual de `edital_de_fora.sugerir` (o campo `chave`) e a mandar o documento pedido e a forma da compra.
- A compra de outro órgão escolhida responde pelos três documentos, porque `edital_de_fora.texto` busca qualquer um deles no portal.
