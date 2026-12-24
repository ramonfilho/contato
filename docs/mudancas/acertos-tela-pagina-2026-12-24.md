## Sem tag, 24/12/2026 (branch acertos-tela-pagina-2026-12-24)

Dois consertos na página `/compras-parecidas` e uma retirada na busca em outros órgãos.

- A espera da busca em outros órgãos muda de frase aos 5, 10 e 15 segundos, como a de Contagem. As frases vêm da página
  (`FRASES_DA_ESPERA_DE_FORA`), e o `tela.js` usa a mesma função nas duas esperas.
- "Trocar" volta com a compra que o servidor escolheu marcada. Antes voltava marcada a sugerida pelo modelo, e quem continuava sem mexer trocava a
  própria escolha. A sugerida continua gravada como sugerida. O aviso de documento que falta passa a olhar a compra marcada.
- A escolha que valia só para um documento continua valendo só para ele depois do "Trocar". Antes a troca gravava para a compra inteira e tirava a
  escolha dos outros documentos.
- Sai a variável `busca_de_fora_reserva_8` (`CONTATO_ENTREGA_RESERVA_8`), com o caminho de código e o teste dela. Estava desligada e perdeu no
  julgamento cego (35, 35 e 35 de 41, contra 36, 36 e 35 de ler 30). O modelo continua lendo 30 compras, na mesma ordem.
- Mudam a função da tela e a dos outros órgãos. Nenhum banco, tabela, migração ou recurso novo na nuvem.
- Testes: `tests/test_entrega_do_edital_de_fora.py`, `tests/test_compras_para_escolher.py` e `tests/test_espera_no_navegador.py` (Chromium sem janela, pulado onde ele não está instalado).
