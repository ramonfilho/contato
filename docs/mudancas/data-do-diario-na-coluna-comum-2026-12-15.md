## Sem tag, 15/12/2026 (branch data-do-diario-na-coluna-comum-2026-12-15)

- A data de publicação que o arquivo de um tribunal traz (o dia em que o órgão publicou o contrato no diário dele) passa
  a entrar na coluna comum `publicada_em` da `publicacao`, e o contrato de tribunal deixa de chegar lá sem data. O dia
  vai como veio, com a hora 00:00 que o formato da coluna pede (`db.dia_em_coluna_de_hora`, em `contato/db.py`, que serve
  a qualquer fonte que só diz o dia), e a data futura, a antiga e a vazia não são mexidas. Palavras do Ramon,
  12/12/2026: "Se é contrato, tem que ficar na mesma tabela dos outros contratos, diferenciando por fonte."
- Quem lê a `publicada_em` passa a ler a data dessa fonte sem mudança no leitor: a condição da fila do modelo forte
  (`classificacao_do_contrato.O_MODELO_FORTE_LE`) e a medição de atraso por fonte (`contratos.atraso_de_publicacao`).
  A lista dos órgãos sem publicação continua olhando só a fonte do período lido.
- Nenhuma migração entrou. Os contratos que já estão na tabela comum só ganham a data quando o
  `python -m contato.tce_mg levar` rodar de novo depois do deploy, e nada disso foi publicado nem carregado na nuvem.
