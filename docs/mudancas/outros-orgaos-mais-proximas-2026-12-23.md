## Sem tag, 23/12/2026 (branch outros-orgaos-mais-proximas-2026-12-23)

- Na página das compras parecidas, quando o modelo recusa todas as compras de outros órgãos, as 3 primeiras da busca aparecem com o aviso de
  que são só as mais próximas, e nenhuma vem selecionada (Decisão 147).
- Ao mostrar os cartões de outros órgãos, a tela pede à função deles que comece a baixar o texto das 3 (Decisão 149, forma A), pela função
  nova `disparar` de `contato/nuvem.py`, que não espera o resultado.
- A página passa a ler a resposta atual de `edital_de_fora.sugerir` (o campo `chave`) e a mandar o documento pedido e a forma da compra.
- A compra de outro órgão escolhida responde pelos três documentos, porque `edital_de_fora.texto` busca qualquer um deles no portal.
- A mesma compra publicada duas vezes no portal conta como uma nas 3 de Contagem, e a lista completa com a candidata seguinte. A regra é
  `mesma_compra`, em `contato/compras_para_escolher.py`: mesmo órgão, processo, número, modalidade, registro de preços e objeto. O cartão diz
  quantas publicações ela tem e abre a que tem o documento da vez. `base_de_leitura.buscar` não muda.
