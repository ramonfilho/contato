## Sem tag, 26/12/2026 (branch roteiro-busca-fornecedores-usuarios-2026-12-26)

- **Busca geral: o tipo e as páginas.** No alto dos resultados há uma lista para escolher o que ver (Tudo, Plano anual, Compras publicadas, Contratos ou Documentos das compras), com
  quantos há de cada um, e ela abre a lista na hora da escolha. Embaixo de cada tipo há páginas numeradas, de 10 em 10, no lugar de "Refine a busca para ver o resto". O tipo e a página
  ficam no endereço (`/busca?q=...&tipo=compra&pagina=2`), e o voltar do navegador abre a lista de antes. A operação `busca.buscar` aceita `tipo` e `pagina`. A página mora agora em
  `contato/busca_na_tela.py`. A aba de fornecedores usa os mesmos números de página (`paginas_numeradas`, em `contato/tela_visual.py`).
- **Fornecedores: a situação de cada contrato.** Todos apareciam "sem situação", porque a tela só olhava o campo `situacao` da fonte, e ele está vazio nos 2.338 contratos: o portal nacional
  publica a situação da compra, e não a do contrato, e o Tribunal de Contas também não a publica. A situação sai agora da rescisão, do cancelamento e da data de fim, já com os aditivos
  (`contato/situacao_do_contrato.py`): "Vigente até 09/10/2027", "Fim previsto em 25/12/2026", "Rescindido em 08/04/2026". O contrato sem data de fim diz "Data de fim não publicada". Em
  27/12/2026, dos 2.229 da aba, 546 estão vigentes, 1.653 têm a última data publicada já passada, 11 foram rescindidos e 19 não têm a data. Vale também para os contratos em outros órgãos
  e para a busca geral.
- A tela nunca diz que um contrato está encerrado só pela data, porque nas duas fontes há contrato prorrogado sem a data nova. No portal nacional, os termos de 474 dos 492 contratos de
  Contagem ainda não foram lidos, e 6 dos 143 conferidos estavam vigentes. No Tribunal de Contas, o contrato 102/2024 vale até 15/04/2027 pelo texto do aditivo, com a data nova em branco, e o
  arquivo só conhece os aditivos até setembro. A aba explica a frase no alto.
- **Usuários: quem cria os acessos da secretaria** (migração 0054). Não existia: só o setor central criava usuário, e ninguém bloqueava nem trocava senha pela tela. Agora o central cria, ou
  autoriza depois, quantos quiser com o perfil "Secretaria, e cria os acessos dela". Quem o tem cadastra, bloqueia e troca a senha dos usuários comuns da própria secretaria. Ele não alcança
  outra secretaria, o setor central, outro que tem o mesmo poder nem a si, e não passa o poder adiante. A operação nova é `acesso.mudar_usuario`, e a regra está no Python e na regra de
  acesso por linha do Postgres. O central também bloqueia e troca a senha de qualquer usuário de secretaria, porque sem isso ninguém poderia bloquear quem tem o poder.
- Quem é bloqueado para na hora: nenhuma operação responde a ele, a sessão aberta fecha, e a entrada diz que o acesso está bloqueado só a quem acerta a senha. A troca da senha fecha as
  sessões abertas antes dela, em até 60 segundos.
- Entre a troca da função e as migrações 0054 e 0055, na publicação, o sistema segue como antes: ninguém cria acesso na secretaria e nada fica guardado. Só a tela de usuários espera a 0054.
- Testes: `tests/test_quem_cria_acessos.py`, `tests/test_situacao_do_contrato.py` e `tests/test_busca_e_custo_do_piloto.py`.
- **As mesmas palavras dão a mesma resposta na tela Compras parecidas** (commit próprio, porque muda o que o modelo recebe, e a publicação pede medida antes). Medido no ar em 26/12/2026,
  "oxigênio" e "Oxigênio" davam respostas diferentes por duas causas:
  1. **O texto.** O modelo do sentido separa a caixa e o acento. Só a maiúscula do começo trocava 3 das 20 compras que o modelo que escolhe lê, e a palavra toda em maiúscula, 13. O pedido vai
     agora em minúscula e com um espaço entre as palavras (`contato/mesmas_palavras.py`). A palavra escrita com acento fica como a pessoa a escreveu, e a escrita sem ele, ou com ele pela metade, ganha
     o que a base mais usa nela (`contato/acentos_da_base.json`). Em 128 palavras soltas, a compra certa está entre as 3 em 44 com o acento devolvido, e em 34 sem ele.
  2. **O modelo muda de resposta.** Com a mesma palavra e a mesma lista, em 7 vezes ele disse igual em 2 e parecida em 5. A primeira resposta fica guardada por 30 dias (tabela
     `resposta_guardada_do_modelo`, migração 0055, `contato/respostas_guardadas.py`) e vale para as próximas, com as etiquetas dos cartões. A chave junta a pergunta, as palavras e as compras lidas:
     se a lista ou a pergunta muda, o modelo responde de novo. A resposta guardada também poupa perto de 1 segundo.
- **Palavras diferentes nunca viram uma só** (27/12/2026). Tirar todo acento e devolver o mais comum fazia "macas hospitalares" chegar ao modelo como "maçãs hospitalares", e a faca, como "faça".
  O arquivo de acentos foi lido inteiro. As 27 palavras que, sem acento, já são o nome de outra coisa ficam como a pessoa as escreveu (`SEM_TROCA`), e o verbo partido pelo pronome
  ("conservá-lo") saiu do arquivo. O mesmo texto dá nome à resposta guardada, e por isso quem pede maçã não recebe a resposta de quem pediu maca.
- **O Novo pedido também separa a maca da maçã.** O Catálogo tem três palavras que só o acento separa (MACA, MAÇA e MAÇÃ), e as três iam para a MAÇA de PVC da ginástica. Agora vale a que a pessoa
  escreveu (`contato/encaixe_no_catalogo.py`). O conserto não muda nenhum dos 681 textos do gabarito e do plano anual.
- **A busca geral abre também nos segundos da publicação** em que a tela já trocou e a função do banco ainda não (`contato/busca_na_tela.py`). Ela quebrava.
- As compras de outros órgãos que um pedido trouxe ficam guardadas por 1 dia no depósito que essa busca já usa, e as mesmas palavras trazem as mesmas (`sugerir_ou_repetir`). O índice novo do dia ou
  um programa novo dão outra busca.
- A busca geral e a de fornecedores já respondiam igual com qualquer caixa, acento e espaço. Há teste novo que cobra isso.
- Para medir o modelo sem a resposta guardada, a bancada continua valendo: ela não guarda nada.
- Testes: `tests/test_mesmas_palavras.py` e `tests/test_encaixe_gabarito.py`.
