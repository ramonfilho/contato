## Sem tag, 01/01/2027 (branch busca-do-item-rapida)

- A busca do item do Novo pedido (operação `pedido.candidatos`) responde os mesmos itens, na mesma ordem e com os mesmos números, com menos trabalho do banco. Em 1.000 textos de compras reais, antes
  e depois deram respostas idênticas. No Mac o tempo do meio caiu de 324 para 155 milésimos, e o do pior de cada 10, de 986 para 471, com as duas versões intercaladas.
- O que mudou na consulta das famílias (`_buscar_contando`, em `contato/encaixe_no_catalogo.py`), que era o grosso do tempo:
  - Entre os itens de mesmo nome e com as mesmas palavras do pedido, só os de descrição mais curta podem aparecer. Os outros saem antes da conta dos pontos.
  - Os pontos são somados em número binário, e o nome é comparado byte a byte. Antes eram número decimal e comparação por idioma, que são lentos. Os pesos são múltiplos de meio, e a soma é exata.
  - O começo do nome do serviço sai da tabela pequena dos nomes, quando a descrição inteira cabe nela. São 2.835 dos 3.029 serviços.
  - A descrição é lida uma vez, no fim, só dos itens que ficaram (`para_o_modelo`).
- Os itens que a tela já mostrava e que a busca dos nomes não achou entram no fim da lista numa ordem fixa. Antes, quando eram dois ou mais, a ordem era a que o Postgres desse. Foram 22 dos 1.000 textos.
- A leitura ganhou prazo de 2 segundos (`contato/leitura_com_prazo.py`). Ao estourar, a busca para, e os itens que já chegaram seguem com a descrição e as contagens. A resposta traz `cortada`, e o
  registro ganha o evento `candidatos-cortados`, sem o texto do pedido. Quem pensa os itens antes, no Mac (`scripts/pensa_os_itens.py`), não tem prazo.
- Nenhum banco, tabela, índice, migração ou recurso novo na nuvem. Para desfazer, basta voltar o código.
- Testes: `tests/test_leitura_com_prazo.py` e `tests/test_resumo_do_catalogo.py`.
