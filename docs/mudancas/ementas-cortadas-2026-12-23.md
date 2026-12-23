## Sem tag, 23/12/2026 (branch ementas-cortadas-2026-12-23)

- O separador das decisões do TCE-MG (`contato/decisoes_tribunais.py`, itens 0.1.8 e 0.1.11) deixa de cortar a ementa em quatro casos: o
  quadro da primeira página no meio dela, a virada de coluna ou de página, a frase "Ministério Público junto ao Tribunal" e a linha
  "Normativa n." da Instrução citada. Para a virada de coluna, `contato/decisoes_atualizacao.py` grava ao lado do N.txt o N.raw (o mesmo PDF
  lido com `pdftotext -raw`), e só a ementa sem pontuação no fim recebe o resto.
- Conferido nas 476 edições das decisões guardadas: 29 ementas mudam, todas para o texto inteiro, 2.307 ficam iguais, e nenhuma decisão some.
  Aparece uma que faltava, a Denúncia 1204067. A chave das 29 e o número de outras 3 (que guardam o quadro dos conselheiros) ficam
  fixados em `contato/dados/chaves_fixadas_das_decisoes.jsonl`, para a recarga não gravar a mesma decisão duas vezes.
- Este pacote não grava nada no banco e não troca rótulo: as ementas guardadas continuam cortadas até uma recarga.
