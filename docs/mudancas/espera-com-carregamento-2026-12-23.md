## Sem tag, 23/12/2026 (branch espera-com-carregamento-2026-12-23)

- A página `/compras-parecidas` abre na hora com a frase de espera e três cartões de carregamento, e o `tela.js` pede a lista e a põe no lugar
  (Decisão 189). "Procurar de novo" mostra a mesma espera. Sem JavaScript, há um botão que faz a busca.
- A espera vai até 20 s, e a frase muda aos 5, 10 e 15 s. Os textos e os tempos ficam em `FRASES_DA_ESPERA`, em
  `contato/tela_compras_parecidas.py`. O vetor de sentido tem 17,5 s deles, no lugar de 1 s, e o modelo que escolhe fica com o que sobrar até
  19,5 s. O meio segundo restante é do site e da rede.
- Passando do prazo, a página mostra as achadas só pelas palavras, sem aviso. `MOSTRAR_SO_PELAS_PALAVRAS` troca isso (Decisão 193, aberta).
- Nada na página diz que a busca falhou nem pede para tentar de novo. O pedido que cai é refeito sozinho dentro dos 20 s. A busca em outros órgãos que
  falha volta só com o botão, e o modelo fora do ar deixa a lista sem nenhuma selecionada.
- `base_de_leitura.buscar` usa a mesma espera do vetor. A busca em outros órgãos não muda. Nenhum banco, migração ou recurso novo na nuvem.
- Testes: `tests/test_compras_para_escolher.py` e `tests/test_vetor_de_sentido.py`.
