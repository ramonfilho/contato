## Sem tag, 24/12/2026 (branch pedido-linha-por-linha-2026-12-24)

- O item do catálogo aparece na própria linha. Quem sai do campo do texto, ou do campo Trocar por outro item, dispara a consulta só daquela linha.
- (a) Abrir pedido com linha ainda sem resposta não grava nada: a página espera a linha, mostra o item e pede para conferir e clicar de novo. A pessoa nunca abre um pedido com item que não viu.
- (a) A linha que falha é refeita sozinha 2 vezes e não segura as outras. Se não voltar, o Abrir pedido leva o envio ao servidor, que procura o item dela, mostra e não grava.
- (b) Cada página faz até 2 consultas ao mesmo tempo, para uma linha lenta não segurar a seguinte. Cada consulta usa uma conexão do banco.
- (b) Com 3 pessoas são até 6 das 10 conexões, e sobram 4. A cópia acordada não soma: a conexão é da cópia, e a consulta usa a cópia que já está livre.
- (c) Contava com código sem repetição só a gravação, em dois lugares: a conferência em processo_da_compra.py e a regra UNIQUE da tabela item_do_pedido. Os dois caem.
- (c) Quem lê já lê por linha: as compras parecidas juntam os textos, a lista de itens sai na ordem da linha, e o redator recebe a compra escolhida, e não os itens. Um teste cobre os três.
- Separar por linha não basta. Medido no ar às 18:59, só lendo, com 3 pessoas e 48 linhas: a do meio levou 0,5 s, 2 passaram de 3 s, e a pior levou 6,5 s.
- A causa é o disco: a consulta passa por 262 MB de tabela e índice, e lê até 13 mil blocos. Ela passa a ler um resumo do catálogo de 27 MB, mantido por gatilho no banco, com a mesma resposta em 702 textos reais.
- (d) A prova fecha com 3 pessoas preenchendo 16 linhas ao mesmo tempo no ar, e nenhuma linha acima de 3 segundos, contados de sair do campo até o item aparecer.
- O teto de linhas é um número só, LINHAS_DO_PEDIDO em contato/tela_visual.py. Ele continua 5, e o tamanho do envio sai dele. Os testes rodam com 16 e com 50.
- Banco: migrações 0048 (código repetido) e 0049 (resumo do catálogo). Nenhum recurso novo na nuvem.
- Todo campo de toda tela é limpo num lugar só, na entrada (`_campos` em `contato/tela_do_piloto.py`): o caractere que não aparece some, e o que vale por
  espaço vira um espaço só. Nenhuma tela limpa campo por conta própria. A senha é a exceção. A página do pedido usa a mesma regra no `tela.js`.
- O segundo clique em Abrir pedido na mesma página abre o processo que o primeiro gravou: a referência sai da página e do pedido, e não de sorteio.
- Sem o resumo do catálogo, ou com ele vazio, a busca lê o catálogo inteiro, como antes. A ordem das linhas da busca fica escrita na consulta.
- A linha que espera para refazer a consulta solta a vaga, e volta a tentar quando a internet volta. O banco para a consulta aos 7,5 segundos.
- Para voltar atrás, desfazer só o código: os arquivos das migrações 0048 e 0049 ficam.
- Testes: `tests/test_pedido_pelo_catalogo.py`, `tests/test_resumo_do_catalogo.py`, `tests/test_encaixe_gabarito.py` e, no Chromium sem janela, `tests/test_pedido_no_navegador.py` e `tests/test_telas_sem_corte_no_navegador.py`.
