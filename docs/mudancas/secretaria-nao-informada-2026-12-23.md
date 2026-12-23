## Sem tag, 23/12/2026 (branch secretaria-nao-informada-2026-12-23)

- Página das compras parecidas (Decisão 183): quando o portal não diz a secretaria da compra, o cartão mostra "Secretaria não informada no
  portal". Antes ele repetia "Unidade Única" ou "Prefeitura Municipal de Contagem", em 27 dos 96 cartões da prova de 23/12/2026.
- A regra: o cadastro de secretarias vem primeiro. Sem ele, conta como não informada a unidade vazia, "Unidade Única" ou só o nome da
  prefeitura ou do município, sem acento e sem maiúscula. Qualquer palavra a mais no nome deixa o cartão com o que o portal escreveu.
- Não cria banco nem tabela: muda só o nome que a leitura devolve ao cartão. A coluna `unidade` da compra não muda.
- Testes: `tests/test_compras_para_escolher.py`.
