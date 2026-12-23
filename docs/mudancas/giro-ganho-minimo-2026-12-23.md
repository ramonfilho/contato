## Sem tag, 23/12/2026 (branch giro-ganho-minimo-2026-12-23)

- Leitura de imagem (a última etapa da leitura das 00:30, Decisão 184): a leitura da página girada só troca a leitura em pé quando a
  legibilidade sobe pelo menos 0,04. Antes qualquer ganho trocava. A conta sai sempre da leitura em pé.
- Medido em 295 páginas escaneadas de Contagem, em 150 pontos: a regra antiga trocava 42 páginas em pé por leitura pior, e com 0,04 são 14.
  Nas duas páginas do caso (compras 9/2026 e 8/2026 do CNPJ 16694465000120), relidas com o código novo, fica a leitura em pé.
  O preço é uma página virada a mais sem conserto, com uns 100 caracteres.
- O script do Mac (`scripts/texto_do_portal.py`) segue a mesma regra, com a mesma constante. A prova da busca fora de Contagem o chama, e o
  comando `envia` dele grava texto no banco. O texto que já está no banco não muda.
- Não cria banco nem tabela: muda só a escolha entre leituras da mesma página.
- Testes: `tests/test_documentos_diarios_na_nuvem.py` e `tests/test_texto_do_portal.py`.
