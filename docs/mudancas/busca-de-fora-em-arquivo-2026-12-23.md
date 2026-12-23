## Sem tag, 23/12/2026 (branch busca-de-fora-em-arquivo-2026-12-23)

- A busca de compras de outros órgãos pode sair de um arquivo, sem banco na hora do pedido (`contato/indice_de_fora.py`). A lista, a nota e a
  ordem são as de `compras_parecidas.buscar`, que passou a dividir com ela a conferência da entrada e a linha da resposta. Nasce desligada
  (`busca_de_fora_no_arquivo = false`).
- Tarefa nova `indice_de_fora` no fluxo diário das 06:00, sem relógio novo: monta o arquivo e o põe no balde de dados. Fica no ar a versão do
  dia, e as duas anteriores são guardadas.
- `contato/palavras_como_no_postgres.py` separa as palavras de um texto como o Postgres, sem banco.
- Relógio opcional que mantém a função acordada (`toque_do_edital_de_fora_ligado = false`).
