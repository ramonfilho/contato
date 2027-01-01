## Sem tag, 01/01/2027 (branch acertos-da-virada)

Dois acertos para o ano que começa. Não há migração.

- **A data sugerida cai em dia útil.** Em Complete o pedido, quando o plano anual não dá a data, a sugestão era o dia de hoje mais 90 dias corridos, e no pedido de 04/01/2027 saía 04/04/2027, um domingo.
  Agora ela passa para o primeiro dia útil (`dia_da_compra`, em `contato/complemento_do_pedido.py`), com o fim de semana, os feriados e os pontos facultativos de `contato/feriados_de_contagem.py`. O ano do plano e
  o da lei do orçamento seguem a mesma data. A data que o plano traz e a que a pessoa escreve não mudam.
- **O edital e o termo de obra não pedem mais PIS e Cofins.** O art. 126, II, do Ato das Disposições Constitucionais Transitórias, posto pela Emenda Constitucional 132/2023, extingue as duas contribuições a
  partir de 2027, e o art. 542 da Lei Complementar 214/2025 revoga os dois artigos de lei que a frase citava. A frase nova pede o demonstrativo dos tributos pela legislação vigente na data da proposta, com os
  créditos, e vale em qualquer ano. Ela deixa de citar o Acórdão 2622/2013 do TCU, a média dos 12 meses e a exceção da construção civil.
  O edital a lê de `contato/textos_do_edital/concorrencia_obras.txt`, e o termo a recebe de `fixa_cabe`, em `contato/redator_ficha.py`. O registro dos documentos antigos de Contagem
  (`contato/dados/modelo_de_documento_de_contagem.json`) fica como foi publicado.
- **O que foi conferido e fica.** O Pasep que a prefeitura paga continua (art. 20 da Emenda 132/2023), e por isso as dotações dele não mudam.

Como se prova: `tests/test_complemento_pela_tela.py`, `tests/test_redator_ficha.py` e `tests/test_texto_do_edital.py`.
