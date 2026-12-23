## Sem tag, 23/12/2026 (branch espera-com-carregamento-2026-12-23)

- A página `/compras-parecidas` abre na hora com "Momento, estamos procurando compras parecidas. Isso pode levar alguns segundos." e três cartões
  de carregamento. O `tela.js` pede a lista e a põe no lugar (Decisão 189). "Procurar de novo" mostra a mesma espera. Sem JavaScript, há um botão.
- A espera vai até 10 s (Decisão 180, "ate 10s espera. Acima, só as palavras"). O vetor de sentido tem 7,5 s deles, no lugar de 1 s, e o
  modelo que escolhe fica com o que sobrar até 9,5 s. O meio segundo restante é do site e da rede.
- Sem o vetor, a lista sai só pelas palavras com o aviso "A busca saiu incompleta. Clique em Procurar de novo.". A chave
  `AVISAR_BUSCA_INCOMPLETA`, em `contato/tela_compras_parecidas.py`, tira o aviso.
- Quando o modelo passa do prazo, a lista sai sem nenhuma selecionada, com o aviso que já existia para o modelo fora do ar.
- `base_de_leitura.buscar` usa a mesma espera do vetor. A busca em outros órgãos não muda. Nenhum banco, migração ou recurso novo na nuvem.
- Testes: `tests/test_compras_para_escolher.py` e `tests/test_vetor_de_sentido.py`.
