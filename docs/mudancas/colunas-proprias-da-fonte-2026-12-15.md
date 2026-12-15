## Sem tag, 15/12/2026 (branch colunas-proprias-da-fonte-2026-12-15)

- A migração 0025 põe na `publicacao` seis colunas vazias para o que só uma fonte publica sobre o contrato, com nome que
  serve a qualquer fonte: `ano_do_exercicio`, `chave_do_orgao_na_fonte`, `natureza_do_objeto`, `veiculo_de_publicacao`,
  `valor_empenhado` e `valor_pago`. Palavras do Ramon, 15/12/2026: "5.4- Ganham lugar."
- O leitor de tribunal (`contato/tce_mg.py`, `_PARA_A_TABELA_COMUM`) leva as seis colunas do arquivo para a linha do
  contrato na tabela comum, na gravação e no `levar`. A tabela do arquivo continua inteira, e a data de publicação não
  muda de lugar.
- Nenhum programa lê as seis colunas ainda. O contrato que já está na tabela comum só ganha os valores quando o `levar`
  rodar de novo, e a prova na nuvem é a contagem, por fonte, das linhas com cada coluna preenchida.
