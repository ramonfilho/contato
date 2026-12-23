## Sem tag, 23/12/2026 (branch normas-decisoes-150-a-152-2026-12-23)

- Decisão 150: entram na base os 4 decretos de compra de Contagem que as normas guardadas citam e que não têm revogação na página: 138/2013
  (6 linhas), 657/2016 (2), 956/2019 (2) e 1.261/2019 (2). Eles passam a ser relidos todo mês. Os outros 13 ficam citados e não guardados.
- Decisão 151: os 7 decretos que a varredura tinha baixado sozinha e só moravam no estado do S3 entram no repositório, com 22 linhas:
  175/2005, 48/2017, 851/2019, 1.094/2019, 1.122/2019, 1.797/2025 e 1.805/2026. O `normas_por_artigo.jsonl` passa de 1.637 para 1.671
  linhas, as de antes iguais. Um banco vazio carregado por ele fica com 70 normas e 1.673 linhas. O histórico dos textos trocados
  (`norma_artigo_anterior`) e os dias da releitura não voltam por esse caminho, porque só moram no banco.
- Decisão 152: `contato/valores_da_lei.py` (novo) lê a página da Lei 14.133 na Câmara a cada 7 dias, de 29/12 a 31/01, dentro da leitura
  das 00:30, e avisa pelo alarme que já existe quando um decreto novo aparece nas notas "Vide Decreto". Quando o decreto está no art. 75, a
  leitura para até o próximo 29/12. Não há agendamento novo na nuvem.
- Testes em `tests/test_decretos_de_compra_e_valores_da_lei.py`, e as contagens da base nos testes que já existiam.
