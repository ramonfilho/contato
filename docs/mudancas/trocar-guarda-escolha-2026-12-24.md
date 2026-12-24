## Sem tag, 24/12/2026 (branch trocar-guarda-escolha-2026-12-24)

- Na página `/compras-parecidas`, Continuar sem mexer nunca troca a escolha do servidor. Antes, quando a lista era refeita, a sugerida pelo modelo vinha
  marcada no lugar da escolhida. Agora vem marcada a escolhida, em Contagem ou nos outros órgãos, e nenhuma quando ela não está na lista ou
  quando ele tinha seguido sem modelo.
- Vale também para o Voltar do navegador, para a tecla Enter (que gravava a compra do primeiro cartão), para a forma dita na etapa do edital e para dois
  cartões que dividem uma republicação.
- A lista assinada leva a escolha que valia quando a página foi montada. A página velha, de outra aba, não grava por cima da escolha feita depois:
  ela volta com "A lista desta página não vale mais. Escolha uma das compras abaixo.", frase que já existia.
- O alto da lista diz qual é a escolha atual. Sem escolha no processo, a sugerida continua marcada, como antes.
- Só a função da tela muda. Nenhum banco, tabela, migração ou recurso novo na nuvem.
- Testes: `tests/test_compras_para_escolher.py` e `tests/test_espera_no_navegador.py`.
