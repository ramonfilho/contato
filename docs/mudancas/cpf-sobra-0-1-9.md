## Sem tag, 24/12/2026 (branch cpf-sobra-0-1-9)

- Some o que sobra do CPF que a leitura de imagem partiu em pedaços, com letras no meio ("CPF: 123 IDA 45 67"), do texto da página, do trecho e das
  duas leituras de cada número em dúvida. A prova no ar de 24/12/2026 achou 3 sinais assim. Vale para o campo "CPF:" e para o número que já tinha
  começado. A regra para no CPF completo, na linha em branco, em outro campo (RG, telefone, processo, lei, item, valor) e no número com forma de
  CNPJ, data, dinheiro, telefone, processo ou prazo.
- O trecho principal da busca geral e os títulos de documento e de parte passam pela mesma regra. A busca lê 120 caracteres a mais de cada lado do
  trecho, em vez de 24, para a palavra CPF antes do corte também contar.
- Some o número de 11 algarismos depois do nome em maiúsculas, dois-pontos e espaço, e o colado a palavra como "Processo:" ou "Telefone:". Ficam o
  celular com DDD depois da palavra de telefone, o processo com o ano no começo ou no fim ou com três zeros à esquerda, e o NIRE.
- Quando o corte do trecho guardado pode ter levado a palavra CPF, os algarismos da ponta somem, menos o número em dúvida. Vale só na página que tem
  a palavra CPF em algum lugar.
- Toda resposta da função do banco, da função dos outros órgãos e da função dos leitores sai por uma porta só, `contato/porta_do_cpf.py`, e a
  operação nova já nasce com a regra. Ficam de fora duas operações (a segunda leitura da imagem e as exigências escritas pela equipe), os campos de
  código e o texto que o próprio servidor digitou e relê na caixa do pedido. O começo do documento da compra aberta, o documento da compra escolhida
  e a descrição do item do plano passam pela regra, e o documento de pessoa em `fornecedor_cnpj` some.
- O pedido e os objetos vão sem CPF ao juiz, ao modelo do vetor de sentido, ao classificador das decisões e à busca em outros órgãos.
- Todo aviso de log dessas funções e todo erro devolvido passam pela regra.
- `tests/test_porta_do_cpf.py` percorre essas saídas com CPF inventado e reprova a que nascer sem a regra.
- Sem migração, e nada é regravado no banco.
- A regra lê o texto inteiro antes de qualquer corte: o pedido de 500 letras, o objeto do juiz e o da escolha, a citação, a pista do órgão, o motivo
  da parte e todo erro. O CPF que começava antes do corte deixava até 10 algarismos. O texto que o banco já guardou cortado perde, ao sair, o
  começo de CPF que ficou no fim. A caixa do pedido continua com o que o servidor digitou.
- Some também o CPF certo com quebra de linha e recuo no meio, escrito um algarismo por vez, ou com sinal de menos, hífen invisível, espaço de
  largura zero, ponto do meio ou traço baixo no lugar do traço. Na segunda leitura, o número sozinho na forma 999.999.999 conta como CPF.
- A descrição do catálogo federal fica fora da regra, e as palavras referência, fabril e fabricante não contam como nome de quem assina.
- O começo de CPF no fim do texto só some no campo que o banco corta, e no tamanho daquele campo. O título do processo fica de fora.
