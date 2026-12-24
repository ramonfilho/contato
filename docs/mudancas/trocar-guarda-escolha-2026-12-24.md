## Sem tag, 24/12/2026 (branch trocar-guarda-escolha-2026-12-24)

- Na página `/compras-parecidas`, Continuar sem mexer nunca troca a escolha do servidor. Antes, quando a lista era refeita, a sugerida pelo modelo vinha
  marcada no lugar da escolhida. Agora vem marcada a escolhida, em Contagem ou nos outros órgãos, e nenhuma quando ela não está na lista ou
  quando ele tinha seguido sem modelo.
- Vale também para o Voltar do navegador, para a tecla Enter (que gravava a compra do primeiro cartão), para a forma dita na etapa do edital e para dois
  cartões que dividem uma republicação.
- Um clique sempre grava, também na página velha, de outra aba. Se ela manda Continuar sem mexer, vale a escolha gravada, sem aviso.
- O alto da lista diz qual é a escolha atual. A sugerida continua marcada sem escolha no processo e quando a escolhida não tem o documento da vez.
- Mudam a função da tela e a do banco, que diz quando a escolhida não serve pela forma (`a_forma_recusa`). Nenhum banco, tabela, migração ou recurso novo na nuvem.
- Testes: `tests/test_compras_para_escolher.py` e `tests/test_espera_no_navegador.py`.
