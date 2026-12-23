## Sem tag, 23/12/2026 (branch leitura-de-imagem-300-dpi-2026-12-23)

- A leitura de imagem (`contato/leitura_de_imagem.py`, a última etapa da leitura das 00:30) desenha a página escaneada em 300 pontos por
  polegada e informa a resolução ao tesseract (`--dpi 300`). Antes eram 150 pontos, e a imagem PGM não guarda a resolução, então o
  tesseract adivinhava. O dígito encostado na borda da tabela saía trocado, e a coluna "N° Termo" da compra 000107/2026 sumia.
- Medido dentro da imagem da nuvem montada no Mac (tesseract 5.5.0): os 5 códigos de despesa, os 9 termos e o "846/2023" saem certos. Em 40
  páginas escaneadas sorteadas, a leitura levou 1,5 vez o tempo e o tesseract foi de 50 para 74 MB no pico.
- A leitura em 300 pontos não acaba com o erro de dígito: na mesma amostra, umas 10 páginas melhoraram em algum
  número e 6 pioraram (2 com dígito trocado, 2 com número perdido e 2 com vírgula ou espaço a mais dentro do número).
- O texto que já está no banco não muda. O "§" continua sem sair, porque o arquivo de português do tesseract não tem o caractere.
