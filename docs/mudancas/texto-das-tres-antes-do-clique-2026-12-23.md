## Sem tag, 23/12/2026 (branch texto-das-tres-antes-do-clique-2026-12-23)

- A função `carga-mapa-compras-edital-de-fora` baixa o texto das 3 compras enquanto o servidor olha os cartões (Decisão 149 do Ramon). A
  `edital_de_fora.sugerir` dispara a `edital_de_fora.preparar` sem esperar, e o clique (`edital_de_fora.texto`) usa o texto guardado, ou baixa na
  hora quando ele não existe. A resposta ganha `de_onde` e `preparacao`.
- O depósito é a pasta `textos_de_fora/` do balde de dados que já existe, com regra de apagar depois de 1 dia (`contato/deposito_de_um_dia.py`).
- Só uma preparação roda por vez na conta, sem repetição e com validade de 60 s, por causa das 10 vagas de execução.
