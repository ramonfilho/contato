## Sem tag, 23/12/2026 (branch cpf-com-qualquer-separador-2026-12-23)

- O CPF escrito no nome da empresa ou no objeto deixa de aparecer com qualquer separador (ponto, traço, espaço, barra ou nenhum). A prova no
  ar da aba de fornecedores achou um nome com espaço antes dos dois últimos dígitos, que a regra anterior não previa.
- A regra mora num lugar só, `contato/cpf_no_texto.py`. Passam por ela a aba de fornecedores, a busca geral, as compras parecidas de Contagem
  e de outros órgãos, a compra já escolhida como modelo, a base de leitura, o processo, as citações do plano e a leitura por página.
- A busca geral e a aba deixam de achar a empresa pelo CPF que estava no nome dela.
- No objeto, o número de 11 algarismos fora da forma de CPF só sai quando os dígitos verificadores conferem. Sem migração.
- No trecho do edital da busca geral e no começo do documento da compra aberta, cada algarismo do CPF vira uma bolinha, mesmo quando o corte
  do trecho cai no meio dele. O texto guardado e o que o redator recebe não mudam.
- O nome do credor sai sem CPF na leitura dos pagamentos. A linha que muda ganha `chave_do_credor`, a impressão digital do nome original, e
  os valores e as somas por mês não mudam.
