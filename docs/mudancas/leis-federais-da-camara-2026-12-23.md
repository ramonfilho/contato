## Sem tag, 23/12/2026 (branch leis-federais-da-camara-2026-12-23)

- A base das normas ganha as 6 normas federais de compras que os decretos de Contagem citam (Decisões 106 e 126), em texto, na pasta nova
  `contato/dados/base_dos_decretos/leis_federais/`: as Leis 8.666/1993 (128 registros por artigo), 10.520/2002 (13), 12.462/2011 (75) e
  13.303/2016 (98), a Lei Complementar 123/2006 (140) e o Decreto 10.818/2021 (8). São 462 registros, e o `normas_por_artigo.jsonl` passa
  de 1.175 para 1.637, com os de antes iguais e na mesma ordem.
- `contato/normas_da_camara.py` (novo): lê a página "Norma Atualizada" de cada norma na Câmara dos Deputados. O Decreto 10.818/2021 não
  tem versão atualizada lá. O texto dele vem da página da publicação original, e a página dos dados da norma diz se consta revogação.
- `contato/normas_corte.py`: os arquivos federais entram no corte por último, com esfera `federal`. A linha "Arts. 89 a 99. (Revogados
  pela Lei...)" vira um registro por artigo. O artigo que tem só o caput vetado deixa de contar como vetado.
- A Lei 14.133 entra na releitura mensal pela página da Câmara. O texto guardado continua sendo o do Planalto, que traz as redações
  antigas. Diferença só de forma ou de nota não muda nada. O artigo cujo conteúdo muda na Câmara com nota nova de lei que o alterou troca
  o texto em vigor, e o anterior fica guardado com as datas. Conteúdo que muda sem essa nota vira aviso, e o texto guardado fica.
- `contato/normas_atualizacao.py`: a varredura relê as 7 páginas federais depois das de Contagem. A recusa da Câmara vira aviso e não
  desfaz a parte de Contagem. `contato/atualizacao_da_noite.py` copia a pasta da semente para o estado que ainda não a tem.
- `contato/normas_por_artigo.py`: a situação dos artigos federais sai do art. 193 da Lei 14.133 (as Leis 8.666 e 10.520, revogadas
  inteiras) e da nota de cada artigo na página da Câmara.
- Testes em `tests/test_leis_federais_da_camara.py`, e as contagens da base nos testes que já existiam.
