## Sem tag, 23/12/2026 (branch texto-das-tres-antes-do-clique-2026-12-23)

- A função `carga-mapa-compras-edital-de-fora` ganha a operação `edital_de_fora.adiantar` (Decisão 149 do Ramon): a página das 3 compras a dispara
  ao mostrar os cartões, e ela baixa o texto das 3. O clique (`edital_de_fora.texto`) usa o texto guardado, ou baixa na hora quando ele não
  existe, e a resposta diz qual dos dois em `de_onde`.
- O depósito é a pasta `textos_de_fora/` do balde de dados que já existe, com regra de apagar depois de 1 dia (`contato/deposito_de_um_dia.py`).
- Só um `adiantar` roda por vez na conta, sem repetição e com validade de 60 s, por causa das 10 vagas de execução.
- A forma sem decisão na medida (inexigibilidade e outras) deixa de ser excluída no edital, a mesma regra da página das 3 compras.
- A tela recebe o nome da função em `CONTATO_TELA_FUNCAO_EDITAL_DE_FORA`.
