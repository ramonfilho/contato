## Sem tag, 23/12/2026 (branch parecida-e-falha-sem-aviso-2026-12-23)

- Na página `/compras-parecidas`, o modelo preenche cinco linhas (o pedido, a candidata mais próxima, o que ela compra, a diferença e o resultado) antes
  de dizer igual, parecida ou diferente. O pensamento continua desligado. Na prova no ar do lote 7, "parecida" não saiu em nenhum dos 4 pedidos.
- Resposta fora desse formato não conta como "nenhuma": ela perde o voto. O limite da resposta vai de 300 para 600 tokens, só nesta pergunta.
- "Procurar de novo" não troca mais de página. O `tela.js` pede a busca por até 20 s, refaz o pedido que cai e, dos 12 s em diante, pede só pelas
  palavras (`so_palavras`). Se nada volta, a lista que estava na tela continua nela, sem aviso. A abertura da página usa o mesmo caminho.
- O texto "Tente de novo em alguns minutos" sai da tela do piloto. No lugar fica "Esta página não abriu agora.".
- O redator e a busca em outros órgãos seguem com a pergunta de antes. Nenhum banco, tabela, migração ou recurso novo na nuvem.
- Só vai ao ar depois de prova cega nova, porque a pergunta ao modelo mudou.
- Testes: `tests/test_juiz_da_base_de_leitura.py` e `tests/test_compras_para_escolher.py`.
