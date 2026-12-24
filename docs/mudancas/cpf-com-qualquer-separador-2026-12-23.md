## Sem tag, 23/12/2026 (branch cpf-com-qualquer-separador-2026-12-23)

- O CPF escrito no nome da empresa ou no objeto deixa de aparecer com qualquer separador (ponto, traço, espaço, barra ou nenhum). A prova no
  ar da aba de fornecedores achou um nome com espaço antes dos dois últimos dígitos, que a regra anterior não previa.
- A regra mora num lugar só, `contato/cpf_no_texto.py`. Passam por ela a aba de fornecedores, a busca geral, as compras parecidas de Contagem
  e de outros órgãos, a compra já escolhida como modelo, a base de leitura, o processo, as citações do plano e a leitura por página.
- A busca geral e a aba deixam de achar a empresa pelo CPF que estava no nome dela.
- No objeto, o número de 11 algarismos fora da forma de CPF só sai quando os dígitos verificadores conferem. Sem migração.
