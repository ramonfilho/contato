## Sem tag, 23/12/2026 (branch segunda-leitura-dos-numeros-2026-12-23)

- A página escaneada ganha uma segunda leitura só dos números, na última etapa da leitura das 00:30 (Decisão 190). Ela desenha a página em 300
  pontos, apaga as bordas das tabelas (`contato/conferencia_dos_numeros.py`) e compara os números com os da primeira leitura.
- O texto guardado continua o da primeira leitura, letra por letra. O número em que as duas discordam fica ao lado dele, com as duas leituras,
  e o número que só uma achou também. Nenhuma das duas é escolhida.
- Medido dentro da imagem da nuvem (tesseract 5.5.0): os 5 códigos de despesa errados das compras 9, 107 e 175 de 2026 saem sinalizados, e os
  9 termos da coluna que faltava também. Em 47 páginas o texto da primeira leitura saiu idêntico ao de antes. Em 40 páginas sorteadas, com
  1.022 números, 14 números certos foram sinalizados à toa.
- A segunda leitura custa 1,5 vez o tempo da primeira (mediana). Ela só começa com o texto do arquivo inteiro pronto. Quando
  o tempo da rodada acaba, o texto é gravado e as páginas que faltam ficam em `paginas_pendentes`.
- A retomada: depois da fila do dia, com o tempo que sobra, cada noite baixa de novo o arquivo com página pendente e faz só a segunda leitura
  dela, até a última ser conferida. A segunda leitura que falha é tentada em até três noites. O arquivo que o portal trocou não é retomado.
- Migração 0046: a coluna `conferencia_dos_numeros` em `texto_do_documento_da_compra`. Não há tabela nova. A função do banco e a imagem do
  contêiner sobem juntas, porque a função antiga recusa o campo novo.
- A busca da tela e a base de leitura do redator devolvem `numeros_em_duvida` em cada trecho. A tela não mostra nada novo.
- Os textos que já estão no banco não são relidos (Decisão 186) e ficam com a coluna nula.
