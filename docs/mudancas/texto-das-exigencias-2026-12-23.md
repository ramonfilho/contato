## Sem tag, 23/12/2026 (branch texto-das-exigencias-2026-12-23)

**A função do banco do piloto passa a devolver o texto das exigências, e não só a contagem (item 0.1.5).**

- A operação `exigencias.textos` não recebe campo, roda numa transação só de leitura e devolve cada exigência em vigor com os 15 campos
  do arquivo. São 620 linhas numa resposta de cerca de 0,5 MB, e o teto da resposta da função é 6 MB.
- `scripts/compara_exigencias_com_o_banco.py` recebe a resposta gravada em arquivo e compara cada campo com os dois arquivos da lista,
  letra por letra. Ele lista a que falta, a que sobra e a que difere, e não chama a nuvem.
- Nenhum banco, tabela, coluna ou mecanismo na nuvem nasce. `exigencias.contar` continua igual.
