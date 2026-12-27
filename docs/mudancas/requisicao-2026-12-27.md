## Sem tag, 27/12/2026 (branch requisicao-2026-12-27)

A compra anda da requisição até o Pronto para publicar, com as três liberações que vêm de fora do setor de compras.

- **A requisição** nasce pronta na mesma hora em que o termo de referência é aprovado, sem modelo de linguagem: itens, quantidades, valores, dotação sugerida, o motivo do estudo técnico, o responsável e o prazo. A pessoa confere, copia para o Sigma e envia. O texto é de `contato/requisicao_da_compra.py`, e a gravação, de `contato/requisicao_no_banco.py`. O responsável, o prazo e o número do SEI que mudam na página da compra mudam nela também, enquanto ela não foi enviada.
- **Há dinheiro?** O setor de compras registra a resposta da CCOAF com sim ou não, o dia e o número. O edital só começa depois do sim. O não devolve a requisição à secretaria, com o motivo.
- **O parecer do jurídico** é favorável, com correções ou contrário, com o arquivo anexado ou o texto. Com correções ou contrário, a compra volta ao edital com o motivo à vista, e precisa de um parecer novo.
- **A autorização da autoridade** abre a última etapa.
- **Pronto para publicar** reúne os documentos, pede os números do edital, do processo, do pregão e do SEI, põe cada um no lugar dele no edital e na minuta, e conta a data da disputa de novo pelos dias úteis do decreto municipal 973/2023 (`contato/regras_da_publicacao.py` e `contato/publicacao_da_compra.py`).
- **O banco** ganha na migração 0064 a resposta, o dia, o número e o texto em `andamento_da_compra`, e a tabela `arquivo_da_liberacao`, para o PDF do parecer. O nome de cada campo de `campo_da_compra` passa a ser conferido pelo código, e um campo novo não precisa mais de migração.
