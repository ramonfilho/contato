# As 3 compras parecidas para o servidor escolher

## Sem tag, 23/12/2026 (branch tres-compras-parecidas-2026-12-23)

- Página `/compras-parecidas?processo=<n>` na tela do piloto (Decisões 138, 140 e 141): 3 compras de Contagem, a que o modelo escolheu na
  frente e selecionada, e as 2 seguintes da busca, com as da mesma secretaria antes (Decisão 145). Cada uma abre na própria página.
- Migração `0043_escolha_da_compra_parecida.sql`: a escolha do servidor, uma linha por escolha, com a regra de acesso do processo. A função
  `apagar_dado_de_teste` passa a conhecer a tabela.
- Operações novas da função do banco: `compras_para_escolher.pedido`, `.candidatas`, `.escolher` e `.modelo`. A última é a que o redator lê.
- Operação direta da tela `compras_para_escolher.listar`, para a prova.
- `contato/formas_que_nao_se_misturam.json` é o único parâmetro de quais formas servem de modelo entre si (Decisões 143 e 144). Vale só para
  o edital, e a página pergunta a forma da compra nova nessa etapa.
- Sem compra parecida em Contagem, a página avisa e procura em outros órgãos sem travar (Decisão 142). Com compra parecida e sem o documento
  da vez, ela oferece a mesma busca (Decisão 16). A busca fica desligada enquanto `CONTATO_TELA_FUNCAO_EDITAL_DE_FORA` estiver vazia.
- `base_de_leitura.buscar` não muda de resposta: a nota de cada compra só saiu para uma função que as duas buscas usam.
- Testes: `tests/test_compras_para_escolher.py`.
