## Sem tag, 24/12/2026 (branch acertos-tela-pagina-2026-12-24)

Dois consertos na página `/compras-parecidas`.

- A espera da busca em outros órgãos muda de frase aos 5, 10 e 15 segundos, como a de Contagem. As frases vêm da página
  (`FRASES_DA_ESPERA_DE_FORA`), e o `tela.js` usa a mesma função nas duas esperas.
- "Trocar" volta com a compra que o servidor escolheu marcada. Antes voltava marcada a sugerida pelo modelo, e quem continuava sem mexer trocava a
  própria escolha. A sugerida continua gravada como sugerida. O aviso de documento que falta passa a olhar a compra marcada.
- Só a função da tela muda. Nenhum banco, tabela, migração ou recurso novo na nuvem.
- Testes: `tests/test_compras_para_escolher.py` e `tests/test_espera_no_navegador.py` (Chromium sem janela, pulado onde ele não está instalado).
