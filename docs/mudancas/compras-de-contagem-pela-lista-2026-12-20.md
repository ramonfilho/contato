## Sem tag, 20/12/2026 (branch compras-de-contagem-pela-lista-2026-12-20)

- A cópia noturna do piloto de compras passa a trazer também as compras de Contagem, lendo da tabela `publicacao` da captação
  (a mesma lista que a captação já lê do Brasil inteiro) em vez do leitor próprio. A função de fora da rede pede à captação a
  operação `compras.ler_do_cliente` e grava no piloto pela operação `compras_do_cliente.gravar`, com as mesmas colunas que o leitor
  gravava. Só entram compras de órgão incluído em `orgao_do_cliente`, e órgão novo da cidade cai em dúvida na mesma noite.
- A migração 0030 da captação guarda o número da compra e a hora de atualização no portal, que o piloto usa na busca por número e
  na releitura de documentos. Valor vazio vindo da captação não apaga o que o piloto já tinha.
- Os relógios do leitor de compras (22:30 e 23:15) saem, e o tempo máximo da função de cópia sobe de 420 para 600 segundos.
  A operação `compras.ler` fica só para disparo manual. Só vale depois da publicação, e a publicação espera o pacote que faz a
  captação ler credenciamento e concurso.
- A reserva diária do PNCP (`carga_mapa/laco.py`, rota atualizacao) passa a gravar também na tabela `publicacao`, pelo mesmo
  caminho do laço (`publicacao.linhas` e `gravar_publicacoes`), depois do evento e antes do cursor. É por ela que a hora nova de
  atualização de uma compra antiga chega à cópia noturna e ao leitor de documentos, agora que os relógios do leitor de compras saíram. O
  terraform da reserva ganha `CARGA_FUNCAO_BANCO`, `CARGA_GRAVA_PUBLICACAO` e `CARGA_GRAVA_MARCA`. A reserva lê só a modalidade 8
  (dispensa) até a Decisão 50 (21/12/2026). Agora a variável `modalidades_reserva` leva a reserva às modalidades 8, 6, 7, 4, 5, 9 e 12, e o evento compra.aberta continua só da dispensa.
- Conserto de 21/12/2026 (conferente): a variável `modalidades_reserva` leva as 13 modalidades (8, 6, 7, 4, 5, 9, 12, 3, 1, 2, 10, 11 e 13),
  as mesmas do leitor que saiu (`contato/compras_do_orgao.py:28`). Medida no portal (17/12/2026, 1 requisição por modalidade): as
  modalidades 1, 2, 10, 11, 13 e 3 têm cada uma 1 página por dia na rota atualizacao, então a cobertura custa cerca de 6 páginas a mais
  por dia na leitura normal, e o leitor horário (`laco.py:756`) não muda (sem `sem_vez` novo).
- Reserva da noite: `aws_scheduler_schedule.reserva_da_noite` (`laco.tf`) chama a reserva às 16:20, 18:20, 20:20 e 22:20 com
  `{"hoje": true}`: lê o dia de hoje até onde a lista está e guarda o cursor sem fechar o dia, e a manhã seguinte continua dali e fecha.
  Atraso da compra atualizada: cerca de 26 h (era 26 h com o leitor e seria 48 h só com a reserva da manhã). Páginas a mais por dia:
  só as releituras da página do cursor, no máximo 13 modalidades x 1 a 2 páginas x 4 chamadas, uns 100 por dia, porque o total do dia é só
  deslocado da manhã para a noite. Compra nova das 5 modalidades raras: mesmo caminho, pior atraso uns 25 h.
- A gravação recusada numa modalidade (`PublicacaoNaoGravada`) vira `erro_de_gravacao` no resumo dela, as seguintes seguem e a chamada falha no fim
  (`falha_da_reserva`). O contador `abertas` conta só o evento que sai.
- A cópia noturna não repete sozinha (`compras_copia.tf`, `aws_lambda_function_event_invoke_config`, 0 tentativas): termina às 00:00 no pior caso.
- Ordem da publicação (`.github/workflows/publica.yml`): o terraform apply (troca a imagem do laço e da reserva) vem antes da migração e do pacote novo
  da função do banco. Nessa janela `BancoLambda` (`carga_mapa/publicacao.py`) reenvia o lote sem `numero_da_compra` e `atualizada_no_portal_em` quando
  a função antiga recusa com "campos desconhecidos" (`contato/publicacao.py`, `_conferir`).
- O arquivo bruto da rota atualizacao passa a ser gravado no S3 também para as modalidades novas da reserva. O cliente do portal já tentava de novo até 3 vezes no 429 (`carga_mapa/pncp.py:176-189`), sem mudança.
- A trava da publicação (`scripts/aws/trava_destruicao.py`) deixa de pedir comando do dono para apagar recurso, pela ordem dele
  de 21/12/2026: "não pode pedir minha aprovação esse tipo de coisa. Faz ficar automático independente da minha autorização."
  O apagamento declarado em `carga_mapa/terraform/apagamentos_declarados.toml` (uma linha por recurso, com o endereço, a PR, a
  data e o motivo) passa sozinho quando o papel da publicação consegue apagar o tipo. O apagamento sem declaração para, com a
  mensagem para o agente dizendo qual endereço declarar e onde. Recurso que guarda dado (banco, cópia de banco, balde, segredo,
  chave, tabela, sistema de arquivos, repositório de imagem) para sempre, declarado ou não, e a substituição da definição de
  tarefa continua passando. Os dois relógios desta PR (`compras_leitor_compras` e `compras_leitor_compras_continuacao`) são as
  primeiras linhas, e a regra `ApagaRelogio` de `infra/github/main.tf` dá ao papel o `scheduler:DeleteSchedule` só nos relógios
  `carga-mapa-*`. A publicação aplica a `infra/github` antes da `carga_mapa/terraform`, então a permissão vale na mesma
  publicação que apaga os relógios. O `scripts/publica.py` não conta o apagamento declarado como destruição acima do esperado.
- Conserto de 21/12/2026 na leitura dos contratos (`contato/contratos_do_cliente.py`): a página de `contratos.ler_do_cliente` estourava o limite de 5 s do banco (a cópia falhou nas 9 tentativas de 19, 20 e 21/12) porque o OR entre o CNPJ e a cidade levava o banco a andar a tabela pela chave primária. Agora a página junta antes as chaves dos contratos do cliente pelos índices do órgão e da cidade (`MATERIALIZED`), corta a posição e traz as colunas pela chave. Sem índice novo e sem mudar a estrutura do banco. Medido no banco real (só leitura): os 2.383 contratos do Município de Contagem saem em 48 páginas de 50, com as mesmas chaves e a mesma soma de conferência da consulta de antes, e toda página abaixo de 2 s de ponta a ponta.
