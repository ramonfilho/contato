## Sem tag, 24/12/2026 (branch cpf-sobra-0-1-9)

- Some o que sobra do CPF que a leitura de imagem partiu em pedaços, com letras no meio ("CPF: 123 IDA 45 67"), do texto da página, do trecho e das
  duas leituras de cada número em dúvida. A prova no ar de 24/12/2026 achou 3 sinais assim. Vale para o campo "CPF:" e para o número que já tinha
  começado. A regra para no CPF completo, na linha em branco, em outro campo (RG, telefone, processo, lei, item, valor) e no número com forma de
  CNPJ, data, dinheiro, telefone, processo ou prazo.
- O trecho principal da busca geral e os títulos de documento e de parte passam pela mesma regra. A busca lê 120 caracteres a mais de cada lado do
  trecho, em vez de 24, para a palavra CPF antes do corte também contar.
- Some o número de 11 algarismos depois do nome em maiúsculas, dois-pontos e espaço, e o colado a palavra como "Processo:" ou "Telefone:". Ficam o
  celular com DDD depois da palavra de telefone, o processo com o ano no começo ou no fim ou com três zeros à esquerda, e o NIRE.
- Limite: quando o corte do trecho guardado leva a palavra CPF e o que resta começa por letras, os algarismos continuam à vista.
- Sem migração, e nada é regravado no banco.
