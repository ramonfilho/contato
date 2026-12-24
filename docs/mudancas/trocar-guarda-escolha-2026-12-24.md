## Sem tag, 24/12/2026 (branch trocar-guarda-escolha-2026-12-24)

- Na página `/compras-parecidas`, Continuar sem mexer nunca troca a escolha do servidor. Antes, quando a lista era refeita, a sugerida pelo modelo vinha
  marcada no lugar da escolhida. Agora vem marcada a escolhida, em Contagem ou nos outros órgãos, e nenhuma quando ela não está na lista ou
  quando ele tinha seguido sem modelo.
- O alto da página da lista diz qual é a escolha atual. Sem escolha para o documento, a sugerida continua marcada, como antes.
- Nenhuma busca a mais, e só a função da tela muda. Nenhum banco, tabela, migração ou recurso novo na nuvem.
- Testes: `tests/test_compras_para_escolher.py` e `tests/test_espera_no_navegador.py`.
