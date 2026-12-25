## Sem tag, 24/12/2026 (branch cinco-copias-do-banco-e-da-tela-2026-12-24)

- Do clique em Compras parecidas até a lista, com várias pessoas juntas depois de um tempo sem uso (Decisão 266). O desenho:
  1. **Cinco cópias ao mesmo tempo:** o relógio de 5 em 5 minutos que já existe manda 5 toques juntos a cada função. Cada toque segura a cópia que o atendeu
     por 0,08 s e devolve o nome dela. Nome repetido faz sair outra leva, segurando o dobro.
  2. **A cópia fica pronta:** a do banco com a conexão aberta e as compras na memória, a da página com os módulos e a chave do modelo lidos.
  3. **Conexões:** ficam 5 abertas. O toque só abre conexão quando não há a de mais ninguém: com 3 pessoas no Novo pedido (6 consultas, pacote 403), a soma no
     instante dele fica em 6, ou 7 quando nenhuma cópia tocada tem conexão para contar. O toque nunca espera vaga. Só passa de 10 se as 6 consultas
     chegarem juntas no 0,08 s do toque, e aí a 11ª espera a primeira das outras acabar. As 5 paradas seguram uns 15 MB dos 90 MB livres do banco.
  4. **Depois da publicação:** ela dá o toque assim que o terraform termina, e as conexões das cópias antigas saem na hora, em vez de ocupar metade do teto por
     minutos. Quem clicar entre a troca da função e o toque (uns 2 minutos no lote 18) ainda paga uma cópia nova.
  5. **Outras funções:** a busca nos outros órgãos tem o mesmo problema (4 s com cópia nova) e entra. Entrar, Início, Processos, Novo pedido e Fornecedores usam
     a da página e a do banco. A aba Fornecedores espera também a do banco da captação, que entra com 4 cópias: 3 pessoas usam 3, e a quarta é a folga dos
     leitores. Com cópia nova, a página levou 2,2 e 2,4 s nos 2 casos do registro, contra 0,1 a 0,2 s. O toque dela não abre conexão e fecha a que a cópia não
     usa há 4 minutos, porque o teto daquele usuário é de 10 e os leitores e as cargas o dividem. A publicação toca de novo depois de trocar essa função, no fim.
  6. **Um pedido só:** o clique pede a página já com a lista (`lista=1`), e a espera com frase aparece na hora. Se a busca falha ou passa de 5 s, a página abre
     como antes, e o tela.js desconta o que a pessoa já esperou.
  7. **Índice das palavras:** a migração 0050 tira a fila do índice dos documentos, que era lida inteira a cada palavra do pedido.
  8. **O caminho até a AWS:** ele fecha depois de uns 25 segundos sem pedido, e abrir de novo custa 0,37 s ao clique. O tela.js o abre com um pedido leve
     quando a pessoa volta a mexer o mouse ou o teclado, sem mexer no site.
  9. **Processador:** a função do banco passa de 1.024 para 1.769 MB, um processador inteiro. Na imagem da Lambda, no Mac, isso não mudou o tempo de uma busca na
     cópia acordada. Na cópia que nasce, abrir a conexão e ler as compras caiu de 60 para 22 ms.
  10. **Aviso:** nenhum agendamento novo. O relógio do toque já está na conferência das 12:10, e os 5 toques recusados pela AWS terminam em erro e acendem o
     alarme que a função já tem.
- Custo a mais, por mês: US$ 0,70 pelas cópias e por quem as toca e uns US$ 0,17 pela memória maior no uso de rotina, menos US$ 0,29 porque o toque do
  vetor segura a metade do tempo. Dá perto de US$ 0,58. A conta das cópias está em `custo_por_mes`, com teste.
- O que só acontece de vez em quando: perto de 1 página em cada 450 cai no 0,08 s em que as 5 cópias estão ocupadas com o toque e espera uma cópia nascer.
- Está por cima do 403 (1a5e1c1), porque a numeração das migrações não aceita salto. `git diff 1a5e1c1` mostra só o que é deste pacote.
- Nos arquivos que os dois pacotes mudam, são deste: em `contato/tela_do_piloto.py`, o toque, `_compras_parecidas`, o `molde` em `_processos` e o `lista=1` em
  `_para_onde_volta`. Em `contato/tela_estatica/tela.js`, o parâmetro `ja` de `contarFrases` e `pedirBusca` e os dois blocos antes de Fornecedores (o clique e o caminho até a AWS). Em
  `contato/tela_visual.py`, o `molde` de `pagina_processos`. No `O_QUE_EXISTE.md`, uma linha.
- Medido no Mac, com a página e o banco de verdade, no navegador sem janela, e com as esperas de fora sorteadas das medidas no ar de 24/12/2026, do clique
  até a lista depois de um tempo sem uso. Com 3 páginas juntas, antes: 2,97 s na mediana, 3,42 no pior de 42, e 16 acima de 3 s. Agora: 1,93 s na mediana e
  2,60 no pior de 96, quando a pessoa mexe o mouse 0,7 s antes de clicar, e 2,31 s e 2,63 (42 páginas) quando não mexe. Com 5 juntas: 1,96 s e 2,53 no pior de 70, e
  2,41 e 2,83 sem mexer. Nenhuma passou de 3 s. Essa conta não inclui cópia nascendo.
- O número que fecha a prova no ar, escrito antes de publicar: com 3 páginas juntas depois de 15 minutos sem uso, nenhuma acima de 3 s do clique até a lista. Com
  5 juntas, medir e anotar. O robô da prova move o mouse meio segundo antes de clicar, como uma pessoa. O clique seco soma 0,4 s.
- Para voltar atrás, desfazer só o código: o arquivo da migração 0050 fica, e o índice sem fila serve ao código antigo.
- Testes: `tests/test_copias_do_sentido.py`, `tests/test_tela_toque.py`, `tests/test_conexao_da_funcao.py`, `tests/test_compras_para_escolher.py`,
  `tests/test_sistema_volta_sozinho.py`, `tests/test_base_de_leitura.py` e, no Chromium sem janela, `tests/test_espera_no_navegador.py`.
