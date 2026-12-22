## Sem tag, 21/12/2026 (branch pedido-texto-livre-regua)

- O encaixe do texto livre do pedido no Catálogo Federal escreve número e unidade do mesmo jeito no catálogo e no pedido. A migração
  0036 do banco do piloto cria `normaliza_numero_do_catalogo` (a unidade colada se separa e o ponto de milhar sai) e recria a coluna
  `busca` por ela, e `contato/encaixe_no_catalogo.py` e `contato/catalogo_federal.py` passam o pedido pela mesma regra. "amoxicilina
  500mg" e "ar condicionado split 12000 BTUs" passam a escolher o item certo, e o gabarito foi de 44 para 45 acertos no item.
- A tabela `sinonimo_do_catalogo` (mesma migração) e o carregador `contato/sinonimos_do_catalogo.py`: com a confiança baixa, o encaixe
  troca o sinônimo que está no pedido pelo nome do catálogo e busca de novo. A tabela nasce vazia.
- A escolha pelo modelo entre os 10 primeiros candidatos, pelo gateway (`contato/modelo.py`, tarefa `escolher_no_catalogo`, com o Haiku
  5.5 de padrão e o modelo trocável na configuração da instância), DESLIGADA atrás de `ENCAIXE_ESCOLHA_PELO_MODELO`, com as linhas em
  paralelo e volta para a busca depois de 1,5 s.
- A tela do pedido mostra os mesmos 10 candidatos como botões de opção, com o escolhido (pelo modelo ou pela busca) só pré-selecionado, e o
  servidor troca com um clique. O gabarito foi de 50 para 51 entre as opções da tela.
- A tabela `troca_no_encaixe` (mesma migração) guarda cada troca do servidor no Abrir pedido: o texto, a busca digitada, o item sugerido e
  quem sugeriu, o item escolhido, o usuário e a hora. Só registro, sem aprendizado automático.
- No intervalo da publicação em que o código novo já está no ar e a migração do piloto ainda não rodou (o terraform apply vem antes da
  função carga-mapa-compras-migracao em `.github/workflows/publica.yml`), `catalogo_federal.tem_a_estrutura_do_encaixe` faz a busca seguir
  a regra antiga, o encaixe não procurar sinônimo e o pedido abrir sem gravar a troca.
- A escolha pelo modelo grava o custo de cada chamada em `chamada_de_ia` (passo `encaixe_do_pedido`), pela thread principal, depois de as
  linhas voltarem. Antes, a chamada sem registro abriria outra conexão por chamada e gravaria numa tabela que o banco do piloto não tem.
- `analises/medir_pedidos_no_catalogo.py`: o encaixe de um arquivo de pedidos, com o item escolhido, a tela, os candidatos e o tempo.
