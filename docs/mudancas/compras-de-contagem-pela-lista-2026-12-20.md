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
