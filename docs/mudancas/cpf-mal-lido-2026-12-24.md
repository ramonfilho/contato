## Sem tag, 24/12/2026 (branch cpf-mal-lido-2026-12-24)

- O texto da página que a base de leitura entrega à redação sai sem CPF: cada algarismo vira uma bolinha. O texto guardado no banco não muda.
- O CPF que a leitura de imagem errou também some, no texto da página e nos números em dúvida (o trecho e as duas leituras): o número logo depois
  da palavra CPF, com algarismo a menos ou letra no meio, o que vem colado ao nome na assinatura digital e o de forma de CPF com um algarismo
  a menos ou uma letra no fim. A regra é `cpf_mal_lido_com_bolinhas`, em `contato/cpf_no_texto.py`.
- Nos números em dúvida, o número solto de 11 algarismos também some, porque ali a leitura já é duvidosa. O CNPJ, a data e a lei ficam.
- Sem migração, e nada é regravado no banco.
