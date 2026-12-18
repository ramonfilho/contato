# O que existe e o que ainda não existe no sistema de captação

Este arquivo é o documento único do sistema de captação, que é o código deste repositório. Ele tem duas listas: o que
já existe, com o lugar de cada peça, e o que ainda não existe. Quem vai mexer no sistema lê este arquivo antes de
pesquisar o código.

A regra é de 08/12/2026. O Ramon escreveu às 07:27: "Vamos tornar parte do processo de programação a documentação do
que já temos, e do que não temos, pois se tivessemos isso documentado, vc não estaria tendo que pesquisar isso agora,
confere?" Às 07:40 ele aprovou a forma: "Sim, para os três." Os três pontos são um arquivo por sistema dentro da pasta
de código com as duas listas, um teste automático que reprova a mudança de código que não atualiza o arquivo, e a
primeira versão tirada do levantamento da base de contratos feito no mesmo dia.

## Como manter

Toda PR (o pacote de mudança que pede para entrar na linha principal do código) que muda código muda também este
arquivo. O teste da seção 3 reprova a que não muda.

1. Peça nova, peça que saiu ou peça que mudou de lugar altera a lista 1.
2. O que faltava e passou a existir sai da lista 2 e entra na lista 1.
3. Falta descoberta no meio do trabalho entra na lista 2.
4. Mudança que não mexe em nenhuma das duas listas (um conserto dentro de uma peça, por exemplo) ganha uma linha na
   seção 4, com a data e o que mudou.

Esta primeira versão cobre a parte que o levantamento de 08/12/2026 leu: a leitura das compras públicas e o que liga
uma compra a uma cidade, a um órgão e a um produto. As outras partes do sistema ainda não estão nas listas, e isso é o
item 14 da lista 2.

A regra de nome de tabela do banco, escrita pelo Ramon em 09/12/2026, é "O nome da tabela tem que dizer, em linguagem humana e natural, do que se trata.". Por ela, a migração `contato/migrations/0014_nomes_das_tabelas.sql` (11/12/2026) trocou os cinco nomes que ele escolheu em 09/12 e 11/12/2026: a tabela `publicacao_produto` virou `contrato_potencial`, a `leitura_fonte` virou `progresso_da_leitura_por_data_e_fonte`, a `porta` virou `forma_de_contato`, a `runs` virou `historico_de_execucao_dos_programas_com_custo_e_erro` e a `meta` virou `identidade_do_banco_e_ponto_de_parada_de_cada_fonte`. O nome antigo continua respondendo como visão, que lê e grava na tabela de nome novo, até a versão instalada no Mac e os programas de fora do repositório serem trocados, e o caminho de volta está em `contato/migrations/volta/0014_nomes_das_tabelas.sql`, com teste de ida e volta em `tests/test_migracoes.py`. O nome das operações da função do banco (`runs.gravar`, `runs.ler` e `runs.gasto_hoje`) e o da função `contato-venda-porta` não mudaram. No catálogo (`instancias/produtos.toml`), desde 11/12/2026 o fundo de saúde não é comprador separado (o lembrete de consulta e a central de voz ficam com a prefeitura), o serviço de água e esgoto e o instituto de previdência são alvo próprio, e o consórcio de cidades recebe os 27 produtos.

## 1. O que existe (e onde fica)

### 1.1 A leitura das compras no Portal Nacional de Contratações Públicas

O Portal Nacional de Contratações Públicas (PNCP) é o site do governo federal em que os órgãos públicos publicam
compras, contratos e atas. Na nuvem, o sistema lê dele duas listas, do Brasil inteiro: as compras por dispensa (a
compra sem licitação, que o Portal chama de modalidade 8) e os contratos. O leitor roda na nuvem da Amazon desde
13/11/2026 e gravou a tabela antiga `compra` de 16/11 a 10/12/2026. Desde 08/12/2026 ele grava a tabela única `publicacao`
e o registro de leitura `progresso_da_leitura_por_data_e_fonte`, e relê sozinho o dia incompleto, com a chave `grava_publicacao` ligada (seção
1.7). No mesmo dia ele ganhou a leitura da lista de contratos, atrás de outra chave, a `grava_contratos`, ligada pela
mesma publicação que aplicou a mudança de banco número 7 (item 1 da lista 2).

| Peça | O que faz | Onde fica |
|---|---|---|
| O cliente do Portal | Pede uma página da lista de compras à API de consulta do Portal, com 50 compras por página e 3 segundos entre um pedido e o seguinte. | `carga_mapa/pncp.py` |
| O leitor | Acorda de 15 em 15 minutos e lê o fim da lista de hoje, de ontem e de anteontem, cada dia a partir do seu cursor (a marca de até onde a rodada anterior leu). Ontem e anteontem continuam abertos porque o Portal entrega o fim da lista de um dia depois da meia-noite. Essa leitura dos três dias está no código desde 08/12/2026 e chega à nuvem pela publicação automática da seção 1.7. A imagem anterior da função (0.5.7) fechava o dia na primeira rodada depois da meia-noite. | `carga_mapa/laco.py`, pela entrada `handler`. Na nuvem ele é a função `carga-mapa-laco-pncp`. O relógio está em `carga_mapa/terraform/laco.tf`, e o intervalo, a modalidade e a lista lida estão em `carga_mapa/terraform/variables.tf`. |
| O arquivo bruto | Guarda a resposta do Portal sem mexer, um arquivo por página lida, e guarda o cursor. | `carga_mapa/armazem.py`. No armazenamento de arquivos da Amazon (o S3), as páginas ficam na pasta `bruto/pncp/publicacao/` e o cursor na pasta `estado/`. |
| O aviso `compra.aberta` | Sai para o canal de avisos da nuvem a cada compra que ainda aceita proposta. Pelo código, a única regra do canal copia o aviso para um registro de log, e nenhum programa age em cima dele. | `carga_mapa/evento.py`. O canal e a regra do log estão em `carga_mapa/terraform/main.tf`. |
| A linha da compra | Cada compra lida, aberta ou não, vira uma linha da tabela `publicacao`, com a etapa compra. Ler a mesma compra de novo atualiza a linha em vez de criar outra. Desde 10/12/2026 o leitor não grava mais na tabela antiga `compra`, e a mudança de banco 0011 a apaga. | `carga_mapa/publicacao.py` monta a linha e chama a função do banco, pela função `pedir` de `carga_mapa/compra.py`. `contato/publicacao.py` confere e grava. A tabela antiga nasceu em `contato/migrations/0003_compra.sql` e sai em `contato/migrations/0011_apaga_compra.sql`. |
| A linha da publicação | Cada compra lida vira também uma linha da tabela única `publicacao`, com a fonte, a etapa, a esfera e o poder do órgão, a unidade, o processo, a base legal, o registro de preços, o valor homologado, a situação e o sistema que publicou. A gravação fica atrás da chave `CARGA_GRAVA_PUBLICACAO`, que nasce desligada. | `carga_mapa/publicacao.py` monta a linha e chama a função do banco. `contato/publicacao.py` confere e grava. A tabela nasce em `contato/migrations/0006_publicacao.sql`. |
| O registro de leitura | Guarda, por fonte, por lista e por dia, quantas compras o Portal disse ter, quantas o banco tem e quando a leitura aconteceu. O leitor grava a linha de cada dia que lê. | A tabela `progresso_da_leitura_por_data_e_fonte` nasce em `contato/migrations/0006_publicacao.sql`, e quem grava e lê a linha é `contato/publicacao.py`. |
| A releitura do dia incompleto | A cada rodada, depois dos três dias abertos, o leitor confere no registro os dias fechados dos últimos 30 dias e relê do Portal o dia sem linha ou com menos de 98% do total no banco, em lotes de 10 páginas e até 30 páginas por rodada. O dia que continua abaixo dois dias depois vira um e-mail pelo tópico de alerta, uma vez por dia. | `carga_mapa/laco.py`, na função `reler_incompletos`. A regra do e-mail está em `carga_mapa/terraform/alerta.tf`. |
| A leitura dos contratos | Depois das compras, a mesma rodada lê a lista de contratos do Portal por data de publicação, com 500 contratos por página, e grava cada contrato (e cada empenho) na tabela `publicacao` com a etapa contrato: o órgão e o CNPJ, a cidade, o objeto, o fornecedor quando é empresa, o valor, a assinatura, o início e o fim da vigência, o link da página do contrato no Portal e a chave da compra de origem. Ela usa a mesma conferência dos dias fechados, com janela de 365 dias, do dia mais novo para o mais velho e até 10 páginas por rodada, e fecha cada dia contra o total do Portal no registro de leitura (a lista `contrato`). É assim que os 12 meses passados entram, sem script rodado à mão. Contrato não vira aviso nem linha da tabela `compra`. A leitura fica atrás da chave `grava_contratos` do Terraform (`CARGA_GRAVA_CONTRATOS` na função), ligada desde 08/12/2026, e só vale com a `CARGA_GRAVA_PUBLICACAO` ligada. | `carga_mapa/laco.py`, nas funções `rodar_contratos` e `reler_incompletos`. `carga_mapa/pncp.py` monta o pedido, com espera de 55 segundos. `carga_mapa/publicacao.py` monta a linha, na função `linha_contrato`. As três colunas novas nascem em `contato/migrations/0007_publicacao_contrato.sql`. No S3, as páginas ficam na pasta `bruto/pncp/contratos/`. |
| A função do banco | É a única peça da nuvem que abre o banco. Ela aceita uma lista fechada de operações. As que o leitor chama se chamam `publicacoes.gravar`, `leituras.gravar` e `leituras.ler`. A operação `compras.gravar`, que gravava na tabela antiga `compra`, saiu em 10/12/2026. Desde 11/12/2026 a operação `consulta.ler` aceita uma consulta de leitura escrita na hora (um comando só, que comece por SELECT ou WITH, em transação só de leitura, com 10 segundos e 500 linhas de limite), e recusa a consulta que cita a visão `destino`. As tabelas `pessoa` e `forma_de_contato` entraram na leitura em 11/12/2026, por decisão do Ramon. O papel do banco `contato_consulta`, sem login, só com SELECT nas 10 tabelas e sem a visão `destino`, está escrito em `carga_mapa/permissoes.py` (função `aplicar_consulta`) e nasce pela operação `papel_de_consulta` da função da migração, que um administrador chama uma vez. Enquanto ele não existe no banco, a consulta roda com o usuário restrito da função, e a resposta diz em `papel` com qual dos dois rodou. As travas ficam em `contato/consulta_livre.py`, e o jeito de chamar está em `docs/runbook.md`, na seção "Fazer uma consulta de leitura na base". Quando ela estoura o limite de 15 segundos por chamada (outra carga segurando a trava de escrita do banco), o leitor repete a chamada até 2 vezes, com 10 segundos de pausa (função `pedir`, em `carga_mapa/compra.py`). | `contato/lambdas/banco.py`. Na nuvem ela é a função `contato-venda-banco`, e o banco é o PostgreSQL `contato-venda`, na Virgínia. |
| A permissão do usuário restrito | Dá ao usuário do banco que a nuvem usa (ele lê e grava linha, e não cria tabela) a escrita nas tabelas que a carga grava. O programa roda à mão, com o usuário dono do banco. | `carga_mapa/permissoes.py` |
| O robô de histórico dos contratos | Desde 09/12/2026 a lista de contratos tem um robô só dela. Ele acorda de 15 em 15 minutos, com 900 segundos por rodada, para de pedir página 90 segundos antes do fim e lê até 40 páginas de 500 contratos por rodada (o teto está na variável `paginas_historico_contratos`). Ele usa a mesma conferência dos dias fechados da linha 'A leitura dos contratos' e o mesmo arquivo de cursor, então continuou do dia e da página em que o leitor tinha parado. Enquanto ele está ligado, o leitor de 15 minutos não lê contrato (o Terraform põe `CARGA_GRAVA_CONTRATOS` em 0 na função dele) e fica só com as compras, e por isso os dois nunca leem a mesma página nem gravam o mesmo cursor. O contrato publicado num dia continua entrando quando o dia fecha, três dias depois, pelo próprio robô, que lê do dia fechado mais novo para o mais velho. O resumo de cada rodada diz as páginas lidas, os contratos gravados e quantos dias da janela de 365 dias ainda faltam. Sem dia para ler, a rodada sai em segundos. A carga dos 12 meses fechou em 10/12/2026 às 20:49:40, e desde 11/12/2026 a variável `historico_contratos_ligado` está em `false`: o relógio do robô fica parado, a função, o log e o cursor continuam existindo, e o leitor de 15 minutos voltou a ler os contratos de cada dia que fecha. Quando o Portal cai no meio de um lote, o robô grava as páginas já lidas como lote parcial e tenta de novo a página que falhou até 2 vezes, com 20 segundos de pausa. | `carga_mapa/laco.py`, pela entrada `handler_historico` e pela função `rodar_historico`. Na nuvem ele é a função `carga-mapa-historico-contratos`, com o relógio e as duas variáveis em `carga_mapa/terraform/historico.tf` e `carga_mapa/terraform/variables.tf`. O cursor fica no S3, em `estado/pncp_releitura_contratos_0.json`, e o registro de cada dia lido fica na tabela `progresso_da_leitura_por_data_e_fonte` (o progresso da leitura por data e fonte). |
| O leitor lento dos contratos antigos | Desde 14/12/2026 a lista de contratos de antes da janela de 365 dias tem um leitor só dela, na função `carga-mapa-leitor-lento-contratos`. Ele acorda uma vez por hora, com 900 segundos por rodada, e lê do Portal os contratos publicados de 01/01/2022 até a véspera da janela do leitor de 15 minutos, um dia por vez, do mais velho para o mais novo, com até 20 páginas de 500 contratos por rodada e 5 segundos entre um pedido e o seguinte. Antes de cada pedido ele confere três coisas: os arquivos da vez do Portal, que o leitor de 15 minutos e o de hora em hora gravam quando começam e quando terminam a rodada, o histórico de execução da leitura diária das assinaturas, pela operação `consulta.ler`, e a hora de Brasília, porque das 6 às 12 ele não pede. Com outro leitor pedindo, ou a menos de 90 segundos da rodada seguinte dele, o leitor lento espera 20 segundos e confere de novo. Na primeira recusa do Portal (HTTP 403, HTTP 429 ou página no lugar do JSON) a rodada para sem nova tentativa, e a seguinte continua do dia e da página guardados. A pausa dobra a cada recusa, de 5 até 60 segundos, e da segunda recusa seguida em diante ele pula rodadas. A gravação é a mesma da leitura de todo dia: o arquivo bruto, a tabela `publicacao` com a etapa contrato, o filtro de palavras e o registro de leitura da lista `contrato`. O modelo barato lê esses contratos dentro do teto diário, e a dúvida deles fica fora do modelo forte (o corte é a publicação antes de 10/12/2025). O resumo de cada rodada sai numa linha de log, com os dias lidos, os dias que faltam, as recusas e os contratos gravados. Quando o período termina ele grava `terminou_em` e não pede mais nada. Ele está no ar desde 14/12/2026, e a primeira rodada do relógio, às 15:43, gravou 410 contratos. Nessa rodada o grupo de log ficou vazio, porque o papel dos leitores não listava o grupo dele, e a linha entrou na declaração `Log` de `carga_mapa/terraform/laco.tf` no mesmo dia. Ele também grava a própria rodada na vez do Portal, num registro que nenhum outro leitor lê e que serve para a conferência. | `carga_mapa/leitor_lento.py` e `carga_mapa/vez.py`. Na nuvem ele é a função, o relógio e as quatro variáveis de `carga_mapa/terraform/leitor_lento.tf` e `carga_mapa/terraform/variables.tf`. O ponto de parada fica no S3, em `estado/pncp_leitor_lento_contratos.json`, e a vez do Portal em `estado/portal_em_uso/` (o registro dele é o `leitor_lento_contratos.json`). O corte do modelo forte está em `contato/classificacao_do_contrato.py`, na constante `O_MODELO_FORTE_LE`. Os testes estão em `tests/test_leitor_lento.py`. |
| O leitor de pregão, concorrência e inexigibilidade | Desde 09/12/2026 as modalidades que o leitor de 15 minutos não lê têm um leitor só delas, na função `carga-mapa-leitor-pregao-concorrencia-inexigibilidade`. Ele acorda uma vez por hora, com 900 segundos por rodada, e lê os avisos de pregão eletrônico (código 6 do Portal), pregão presencial (7), concorrência eletrônica (4), concorrência presencial (5) e inexigibilidade (9). Os códigos foram conferidos no Portal em 09/12/2026: a lista de 08/12/2026 tinha 1.092, 25, 203, 16 e 676 avisos, que somam 2.012 em 43 páginas de 50. Cada rodada lê primeiro os dias abertos (hoje, ontem e anteontem) de cada modalidade e depois confere os dias fechados dos últimos 30 dias, do mais novo para o mais velho, e é por essa conferência que a primeira carga traz os avisos ainda abertos. Cada modalidade tem o cursor dela no S3 e a linha dela na tabela `progresso_da_leitura_por_data_e_fonte` (listas `compra/6`, `compra/7`, `compra/4`, `compra/5` e `compra/9`). O aviso vai para o arquivo bruto e para a tabela `publicacao`, com a etapa compra e a mesma busca dos produtos do catálogo que a dispensa tem. Nada vai para a tabela `compra` nem vira o aviso `compra.aberta`. A rodada para no teto de 60 pedidos ao Portal (variável `pedidos_pregao_concorrencia_inexigibilidade`) ou aos 780 segundos, com 3 segundos entre um pedido e outro, e a rodada seguinte continua de onde esta parou. A modalidade que abre a rodada muda a cada hora. O relógio é desligado pela variável `leitor_pregao_concorrencia_inexigibilidade_ligado`, e o alarme próprio dispara quando 2 das últimas 3 rodadas terminam com erro. Desde 12/12/2026, quando o Portal cai no meio de um dia (nos dias abertos ou na conferência dos 30 dias), o leitor guarda as páginas já lidas como lote parcial, o mesmo mecanismo da reserva e do robô de histórico: elas vão para o bruto, para a tabela `publicacao` e para o cursor, o motivo sai no resumo da modalidade, e a rodada seguinte continua da última página gravada, em vez de reler o dia inteiro. Na conferência dos 30 dias a página que falhou ganha as 2 tentativas a mais, com 20 segundos de pausa. Como na reserva, só vira erro da rodada a modalidade em que a leitura não andou nenhuma página. | `carga_mapa/laco.py` (`rodar_outras_modalidades`, `rodar_modalidade` com `parcial` e `Lista.parcial`), `carga_mapa/terraform/outras_modalidades.tf` |
| A releitura diária | Relê pela lista de compras alteradas os dias já fechados e guarda só o arquivo bruto, sem gravar na tabela `compra`. A compra que ainda aceita proposta vira o aviso `compra.aberta` de novo. Desde 09/12/2026 ela lê em lotes de 10 páginas e guarda, a cada lote, até onde leu (o dia e a página), então a chamada seguinte continua dali em vez de voltar à primeira página, e o aviso do que já foi lido não sai de novo. O dia que não fechou é retomado sozinho nos 7 dias seguintes, antes do dia de ontem. A chamada que avançou sem fechar o dia termina sem erro, com o resumo do que falta, e só vira erro quando o Portal não deixou a leitura andar nada. A varredura diária chama às 06:00, e um relógio próprio chama aos 20 e aos 40 minutos de cada hora, das 6 às 11, na hora de Brasília. A chamada sem nada a fazer sai em segundos, e a função nunca chama a si mesma. Desde 09/12/2026, quando o Portal cai no meio de um lote, a reserva guarda as páginas já lidas como lote parcial, tenta de novo a página que falhou até 2 vezes, com 20 segundos de pausa, e só vira erro a rodada que não andou nenhuma página. | `carga_mapa/laco.py`, pela entrada `handler_reconciliacao` e pelas funções `reconciliar` e `falha_da_reserva`. Na nuvem ela é a função `carga-mapa-reserva-pncp`, chamada pela varredura diária de `carga_mapa/fluxos/carga_diaria.yaml.tftpl` e pelo relógio `aws_scheduler_schedule.reserva` de `carga_mapa/terraform/laco.tf` (os horários estão na variável `horarios_reserva`). O estado fica no S3, em `estado/pncp_reserva_atualizacao_<modalidade>.json`. |
| Os testes dessas peças | Rodam sem rede e sem a nuvem. | `tests/test_carga_mapa.py`, `tests/test_publicacao.py`, `tests/test_contratos_pncp.py`, `tests/test_lambdas.py` e `tests/test_banco_restrito_carga.py` |
| A documentação | A ficha de cada tabela do banco é conferida por teste contra o banco de verdade. O guia da pasta da nuvem tem a ordem de subida de cada versão. | `docs/banco_de_dados.md`, com o teste em `tests/test_documentacao_banco.py`, e `carga_mapa/README.md` |
| A cópia de segurança automática do banco | A nuvem tira uma cópia do banco `contato-venda` todo dia, na janela das 07:08 às 07:38 (hora universal), e guarda as cópias por 7 dias. Com elas o banco volta a qualquer ponto desses 7 dias. Até 11/12/2026 a guarda era de 1 dia. | O valor está em `RETENCAO_BACKUP_DIAS`, no roteiro `scripts/aws/criar_banco_rds.sh`. O banco não é declarado no Terraform, e na instância que já existia a troca foi feita direto na nuvem em 11/12/2026. |
| O banco do piloto de compras de Contagem | Desde 18/12/2026 (declarado, ainda não aplicado) o piloto de compras da Prefeitura de Contagem tem um PostgreSQL 16 só dele, a instância RDS `compras-piloto`, separada do `contato-venda`: db.t4g.micro, 20 GB gp3 cifrados, zona us-east-1d, sem acesso público, cópia de segurança de 7 dias e proteção contra exclusão, a US$ 13,98 por mês. Ele nasce vazio, e as tabelas vêm no passo 2, pela migração. A senha do dono é sorteada pelo Terraform (`random_password`) e fica no estado do carga_mapa, e o banco usa o grupo de segurança `contato-venda-db`, que já aceita o grupo das funções do banco na porta 5432, então nenhuma regra de rede muda. Quem cria é a publicação, pela opção B do Ramon ("pacote do banco, opção B de bola."), depois de o administrador aplicar a pasta `infra/github` uma vez. | `carga_mapa/terraform/banco_compras_piloto.tf`, com a permissão na política `banco-do-piloto` de `infra/github/main.tf` e no teto `infra/github/tetos/publicacao.json.tftpl`. |
| As funções do piloto de compras (passo 2) | Desde 18/12/2026 (escrito, ainda não publicado) o banco `compras-piloto` ganha a instância `compras` (`instancias/compras.toml`), uma pasta de migrações própria e duas funções na rede privada, no mesmo grupo de segurança da função da migração do `contato-venda`. A `carga-mapa-compras-migracao` abre o banco com o usuário dono, aplica `contato/migracoes_compras/` (a 0001 renomeia a tabela da identidade e cria `registro_de_prova_da_ligacao`) e cria o usuário restrito `compras_app` com SELECT, INSERT e UPDATE, sem apagar linha nem criar tabela, e com teto de 10 conexões. A `carga-mapa-compras-banco` é a única que abre o banco com esse usuário, e tem uma lista fechada de operações: `catalogo`, `ping`, `prova.gravar`, `prova.ler` e `rotinas`. O relógio `carga-mapa-compras-rotinas` chama a operação `rotinas` todo dia às 03:00 de Brasília, e a lista de rotinas (`ROTINAS`) está vazia até as PRs dos leitores entrarem. As duas URLs do banco e a senha do usuário restrito chegam às funções como variável de ambiente sensível montada pelo Terraform com senhas sorteadas. A venda e o partido seguem recusando só um ao outro, e o piloto recusa os dois (`contato/guarda.py`). Ainda não foi publicado: a migração e a prova de uma gravação e uma leitura na nuvem vêm depois da publicação. | `contato/lambdas/compras_banco.py`, `contato/lambdas/compras_migracao.py`, `contato/migracoes_compras/`, `instancias/compras.toml`, `carga_mapa/terraform/compras_funcoes.tf`, `scripts/aws/montar_pacote_lambda.sh` e `tests/test_compras_piloto.py` |
| A cópia noturna dos contratos do cliente (passos 7 e 8 do piloto de compras) | Desde 18/12/2026 (escrito, ainda não publicado) a comparação entre fontes aceita a lista de CNPJs dos órgãos de um cliente (`cnpjs` e `ibge` em `contratos.comparar_entre_fontes`, `contato/comparacao_entre_fontes.py`), e passa por todo contrato dele, suspeito ou não, por posição. A operação nova `contratos.ler_do_cliente` da função do banco da captação (`contato/contratos_do_cliente.py`) só lê: devolve, em páginas, os contratos de qualquer fonte desses órgãos com a secretaria, o fim pelos aditivos e o link, e as ligações entre cópias. A rotina `contratos_do_cliente` do relógio diário do piloto (`contato/compras_contratos.py`, registrada em `ROTINAS` de `contato/lambdas/compras_banco.py`) lê tudo antes de gravar, junta as cópias do mesmo contrato num grupo e grava na migração 0006 (`contato/migracoes_compras/0006_contrato_do_cliente_sem_duplicado.sql`): `contrato_do_cliente` (uma linha por contrato), `copia_do_contrato_do_cliente` (uma por cópia, com a fonte e o link) e a visão `contrato_do_cliente_sem_duplicado`. Nada é apagado: o contrato que vira cópia de outro fica marcado como absorvido. A segunda rodada seguida grava 0 linhas. A cidade e os CNPJs vêm das seções `[cliente]` e `[captacao]` de `instancias/compras.toml`. Desde 18/12/2026 (conserto do PR 166) a leitura anda de 50 em 50 contratos, porque com 100 ou 200 a consulta passava do tempo na página 11, e a função da cópia tem 420 s. A função da cópia pede à captação a comparação entre fontes (`comparar_antes`, até 90 s) antes de ler, e a operação `contratos_do_cliente.contar` do banco do piloto só lê e devolve o total, os absorvidos, os que têm secretaria e as cópias. | `contato/contratos_do_cliente.py`, `contato/compras_contratos.py`, `contato/migracoes_compras/0006_contrato_do_cliente_sem_duplicado.sql` |

### 1.2 O que a tabela `compra` guardava (apagada em 10/12/2026)

Ela guarda, de cada compra: o número de controle do Portal, o CNPJ e o nome do órgão, o estado, o código e o nome da
cidade, a modalidade, o modo de disputa, o objeto, o valor estimado, as datas de publicação, de abertura e de fim das
propostas, o link do sistema de origem e as datas da nossa leitura. A ficha completa, coluna por coluna, está em
`docs/banco_de_dados.md`. A mudança de banco 0011 (10/12/2026) apaga a tabela, e só apaga quando toda compra dela
está na tabela `publicacao`, que guarda as mesmas colunas.

A tabela `publicacao` guarda o que a `compra` guarda e mais a fonte, a etapa (compra, contrato ou ata), a esfera e o
poder do órgão, a unidade, o processo, a base legal, o registro de preços, o valor fechado, a situação, a marca de
cancelada e o sistema que publicou. As colunas de fornecedor, de assinatura e de vigência são preenchidas pela leitura
dos contratos (lista 1.1), junto com as três colunas de 08/12/2026: a chave da compra de origem (`chave_compra`), o
link da página do contrato no Portal (`link_fonte`) e o tipo do instrumento (`tipo`, que separa contrato de empenho).
As colunas de adesão e do endereço do documento continuam vazias, porque a lista de contratos não as traz. A chave é
a fonte mais a chave dentro da fonte. A ficha das duas tabelas novas está no mesmo documento.

### 1.3 O mapa de cidades e órgãos, que liga a compra à cidade e ao órgão

| Tabela | O que guarda | Onde fica |
|---|---|---|
| `municipio` | Cada cidade do Brasil, pelo código de 7 dígitos do IBGE. Desde 14/12/2026 nenhum programa baixa o IBGE nem o Siconfi: o download foi apagado, e a tabela fica como a última carga deixou, com 5.571 cidades. Cidade nova ou mudança de nome entra por mudança feita no banco. O CNPJ de cada prefeitura, que esta tabela não guarda, a carga mensal da Receita lê na tabela `orgao`. | `contato/migrations/0001_init.sql` |
| `orgao` | Cada órgão público com CNPJ, com a cidade e o tipo: prefeitura, Câmara, fundo de saúde, fundo de assistência, serviço de água, instituto de previdência, consórcio, associação de municípios, autarquia ou outro. | `contato/migrations/0001_init.sql` |
| `cidades_que_compoem_cada_consorcio` | As cidades que compõem cada consórcio público, uma linha por consórcio e cidade, com de onde a ligação veio e a data do contrato mais recente. A tabela `orgao` guarda do consórcio só a sede. Nasceu em 12/12/2026, vazia. | `contato/migrations/0016_cidades_que_compoem_cada_consorcio.sql` |
| `pessoa` e `forma_de_contato` | As pessoas do mapa público e os canais de contato de cada pessoa e de cada órgão. É delas que a lista final tira o contato. | `contato/migrations/0001_init.sql` |

Quem enche essas tabelas é a carga das fontes públicas (`contato/jobs/carga_fontes.py`, com um leitor por fonte em
`contato/fontes/`), que na nuvem roda pelo programa `carga_mapa/fontes.py`.

Desde 12/12/2026 o código tem mais cinco peças para a tabela `orgao` e uma sexta, a tabela das cidades de cada
consórcio. Elas ainda não foram publicadas na nuvem, e nenhuma agenda chama as duas primeiras (a quinta roda
dentro da carga mensal da Receita, e a sexta tem uma fonte que roda no fim dessa mesma carga e outra que ninguém chama):

1. **O órgão que vem do contrato.** A operação `orgaos.incluir_os_vindos_de_contrato` da função do banco
   (`contato/orgao_vindo_do_contrato.py`) põe no cadastro o serviço de água e esgoto, a previdência municipal, o
   consórcio e a associação de municípios que têm publicação e faltam em `orgao`, com o CNPJ, o nome e a cidade da
   publicação mais recente. O fundo de previdência conta como instituto, o nome com a palavra consórcio é consórcio
   (inclusive a agência reguladora intermunicipal, aprovada pela condição do Ramon de 12/12/2026, perto das 10:15, "se
   ela precisar de algum tipo de produto que a gente oferece ou pode oferecer, eu aprovo", cumprida pela pesquisa
   `estrategia/escritorio_2026-10/dados/agencias_reguladoras_2026-12-12.md` do repositório empregabilidade, e o
   "Consórcio Público da Associação dos Municípios"), a associação
   de municípios ou de prefeituras é o tipo `associacao_de_municipios` (Ramon, 12/12/2026, 09:19: "Associação de
   municípios é justamente um alvo que já discutimos e já falamos que é alvo nosso"), e a companhia de água fica de
   fora. A linha que já existe nunca é regravada, e com o campo `so_contar` nada é gravado. Na contagem em leitura de
   12/12/2026, feita por `analises/contagens/conta_orgaos_vindos_de_contrato.py` antes da associação e da agência
   entrarem, entrariam 1.092 órgãos: 270 de água e esgoto, 564 de previdência e 258 consórcios. Desses, 212 são de
   Minas Gerais. A contagem de 12/12/2026 (`estrategia/escritorio_2026-10/dados/consorcios_e_associacoes_2026-12-12.md`,
   no repositório empregabilidade) achou no Portal 13 associações de municípios e 15 agências reguladoras
   intermunicipais com a palavra consórcio no nome.
2. **O órgão do cadastro sem publicação.** A operação `orgaos.sem_publicacao_no_periodo_lido`
   (`contato/orgao_sem_publicacao.py`) lista os órgãos do cadastro sem nenhuma publicação nos últimos 365 dias. Cada
   linha traz a frase "nada nos 12 meses lidos" quando o período foi lido inteiro e "ainda não lido" quando não
   foi. Em 12/12/2026 eram 79 serviços de água, 214 órgãos de previdência e 128 consórcios, e 38.639 órgãos na soma
   de todos os tipos, com o período lido inteiro (363 dos 363 dias fechados).
3. **A anotação "nome e registro da Receita discordam".** A migração
   `contato/migrations/0015_nome_e_registro_da_receita_discordam.sql` cria em `orgao` a coluna
   `nome_e_registro_da_receita_discordam`, vazia em todas as linhas. O caminho de volta está em
   `contato/migrations/volta/0015_nome_e_registro_da_receita_discordam.sql`.
4. **O tipo `associacao_de_municipios`.** A migração `contato/migrations/0017_associacao_de_municipios.sql`
   refaz a conferência `orgao_tipo_check` com o valor novo, sem tocar em linha nenhuma, e o caminho de volta
   (`contato/migrations/volta/0017_associacao_de_municipios.sql`) regrava a associação como `outro` antes
   de refazer a conferência antiga. A lista de tipos de `contato/situacao.py` (`TIPOS_DE_ORGAO`) e a medição pelo nome
   de `contato/medicao.py` conhecem o tipo, e no catálogo (`instancias/produtos.toml`) a associação de municípios recebe
   os 27 produtos, a mesma lista do consórcio. A migração `contato/migrations/0016_cidades_que_compoem_cada_consorcio.sql`
   (a tabela vazia das cidades de cada consórcio, com o caminho de volta) viaja nesta mesma publicação só como arquivo,
   porque a numeração das migrações não aceita salto (`db.listar_migracoes`) e a 0017 já tinha esse nome na PR seguinte.
   O leitor que enche a tabela vem na PR das cidades de cada consórcio.
5. **A seleção pelo tipo jurídico na carga da Receita (passo 3 do desenho de 11/12/2026).** O filtro da Receita
   (`contato/fontes/receita.py`, funções `selecionar_por_tipo_juridico`, `tipo_pelo_tipo_juridico` e
   `nome_e_registro_discordam`) ganhou o passo 0: antes de ler os estabelecimentos, ele lê as Empresas e seleciona o CNPJ
   cujo registro na Receita é de consórcio público (naturezas 1210 e 1228), ou é de associação privada (3999) com nome
   de associação de municípios, ou é municipal (1031, 1120, 1155, 1180, 1279, 1309 e 1333) com nome de água e esgoto, de
   previdência, de consórcio ou de associação de municípios, pela regra de nome de `contato/orgao_vindo_do_contrato.py`.
   A agência reguladora intermunicipal com registro de consórcio entra como consórcio (a condição do Ramon de 12/12/2026,
   perto das 10:15, "se ela precisar de algum tipo de produto que a gente oferece ou pode oferecer, eu aprovo", foi
   cumprida pela pesquisa `agencias_reguladoras_2026-12-12.md` da pasta do Escritório). O estabelecimento ativo entra no alvo quando
   está na atividade 8411-6/00, como sempre, ou quando o CNPJ dele foi selecionado. Quem entra pela seleção leva o tipo
   que o fez entrar (saae, rpps, consorcio ou associacao_de_municipios) e a anotação
   `nome_e_registro_da_receita_discordam`: 1 quando o nome diz um tipo e o registro diz outro (a água fora da autarquia
   municipal, a previdência fora da autarquia e do fundo municipal, o registro de consórcio sem a palavra no nome, o
   nome de consórcio com registro municipal comum e o nome de associação de municípios fora do registro 3999), 0 quando
   concordam. Quem entra pela atividade fica com o tipo de `classificar_tipo` (que desde 12/12/2026 também dá
   `associacao_de_municipios` pelo nome) e a anotação vazia. O job do Glue (`carga_mapa/receita_spark.py`) tem o mesmo
   passo 0, com os parâmetros `--naturezas-municipais`, `--naturezas-consorcio` e `--naturezas-associacao` (vazio
   desliga), e grava os mesmos bytes. No registro 3999, só a linha de Empresas que fala em municípios ou prefeituras volta
   ao driver do Spark, porque a 3999 é o registro de toda associação privada do país. Na lista
   da medição de 11/12/2026 (`analises/contagens/conta_filtro_receita_por_tipo_juridico.py`), a seleção acrescenta 3.172
   órgãos ao cadastro: 540 de água e esgoto, 1.966 de previdência e 666 consórcios (646 pelo registro e 20 pelo nome), 450
   de Minas Gerais, e 507 deles levam a anotação 1, sem contar a associação de municípios com registro 3999, que a lista
   da medição não traz (o Portal tem 13 associações de municípios com contrato, 8 delas com registro 3999, contadas em
   `estrategia/escritorio_2026-10/dados/consorcios_e_associacoes_2026-12-12.md` do repositório empregabilidade). A carga
   de dezembro de 2026 é a primeira que roda com o passo 0.
6. **As cidades que compõem cada consórcio (passo 4 do desenho de 11/12/2026).** A migração
   `contato/migrations/0016_cidades_que_compoem_cada_consorcio.sql` cria a tabela `cidades_que_compoem_cada_consorcio`,
   vazia: uma linha por consórcio e cidade, com de onde a ligação veio, a data do contrato mais recente e a hora da
   leitura, com chave para `orgao` e para `municipio` (a `orgao` guarda do consórcio só a sede). O caminho de volta está
   em `contato/migrations/volta/0016_cidades_que_compoem_cada_consorcio.sql`. Quem acha os pares é o leitor
   `contato/fontes/tce_mg_consorcios.py`, nos arquivos anuais de contratos do TCE-MG já baixados no Mac (853 cidades de
   Minas, 2022 a 2026): a cidade que tem contrato com um consórcio compõe o consórcio, o contratado é consórcio pelo CNPJ
   das listas ou pelo nome, e o contrato de rateio (lei 11.107/2005) vale mais do que outro contrato. A função do banco
   ganha quatro operações em `contato/cidades_do_consorcio.py`: `consorcios.gravar_cidades` (grava os pares, até 5.000
   por pedido, só para o consórcio que está em `orgao`), `consorcios.cidades_de_um_consorcio`,
   `consorcios.de_uma_cidade` e `consorcios.contar_cidades_conhecidas`. A fonte só cobre cidade de Minas: o consórcio de
   outro estado fica sem cidade conhecida até outra fonte entrar. Na contagem em leitura de 12/12/2026
   (`analises/contagens/conta_cidades_de_cada_consorcio.py`), o leitor passou por 611.002 contratos de 852 cidades (2022
   a 2026), 9.231 deles com um consórcio como contratado, e achou 2.133 pares consórcio e cidade (417 por rateio e 1.716
   por outro contrato) de 323 consórcios. Dos 307 consórcios do cadastro de hoje, 56 ficam com cidade conhecida e 251
   sem (dos 74 de Minas, 53 com e 21 sem), e a sede está entre as cidades em 32 dos 56. Dos 666 consórcios da lista da
   Receita de 11/12/2026, 87 ficam com cidade conhecida e 579 sem (dos 142 de Minas, 87 com e 55 sem). Os outros 180
   consórcios com cidade só foram achados pelo nome do contratado e não estão em nenhuma das duas listas, e esse número
   não foi conferido um a um (a palavra consórcio também aparece em consórcio de empresas).
   A segunda fonte é o Portal Nacional, pela tabela `publicacao` que o laço do Portal já enche: a cidade que publicou
   contrato ou empenho com o consórcio como fornecedor (`publicacao.fornecedor_cnpj`) compõe o consórcio, e o objeto
   com a palavra rateio é o sinal mais forte. Os pares dessa fonte levam `contrato_de_rateio_no_portal` ou
   `outro_contrato_no_portal` em `de_onde_veio` (os dois valores entram na lista fechada pela migração
   `contato/migrations/0018_cidades_do_consorcio_pelo_portal.sql`, com a volta em `contato/migrations/volta/`, porque a
   0016 já estava aplicada na nuvem), e o rateio de uma fonte vence o outro contrato da outra. A operação
   `consorcios.gravar_cidades_pelo_portal` da função do banco (`contato/cidades_do_consorcio.py`,
   `gravar_pelo_portal`) lê uma fatia de `publicada_em` (`publicada_de` inclusive e `publicada_ate` exclusive) dos
   contratos do Portal na esfera municipal e grava os pares cujo consórcio está em `orgao`. O job
   `contato/jobs/carga_cidades_dos_consorcios.py` roda isso em fatias de 15 dias sobre os últimos 12 meses, e é o último
   comando da varredura mensal da Receita em `carga_mapa/fontes.py`, depois que a carga da Receita regravou `orgao` com
   os consórcios. A cidade de qualquer estado entra por essa fonte. Na leitura de 12/12/2026 da tabela `publicacao` da
   nuvem (3.356 contratos municipais com um consórcio do cadastro como fornecedor, de 973 CNPJs), eram 1.100 pares de
   679 cidades e 248 consórcios, 233 por rateio (98 consórcios) e 867 por outro contrato. Esses números são da tabela como
   estava no dia, e o job ainda não rodou em lugar nenhum.
7. **A classificação de cada contrato pela leitura do objeto (12/12/2026).** A migração
   `contato/migrations/0021_classificacao_do_contrato_potencial.sql` cria a tabela `classificacao_do_contrato_potencial`,
   vazia: uma linha por contrato, produto e termo, com a classificação (`produto_nosso`, `modulo`, `servico_de_pessoas` ou
   `fora`), a marca de dúvida, o motivo e quem classificou. O caminho de volta está em
   `contato/migrations/volta/0021_classificacao_do_contrato_potencial.sql`. A operação `classificacoes.gravar` da função
   do banco (`contato/classificacao_do_contrato.py`) confere a lista inteira antes de gravar, regrava o item que já existe
   e deixa de fora o que não está em `publicacao`. A escrita do usuário restrito está em `carga_mapa/permissoes.py`, a
   ficha da tabela em `docs/banco_de_dados.md`. Desde 13/12/2026 o texto do critério da leitura mora no código publicado,
   em `contato/criterio_da_classificacao.py`, com o identificador de versão `2026-12-13`, as frases do Ramon citadas com
   a data e a régua que traduz a categoria da resposta para a classificação da tabela. A migração
   `contato/migrations/0022_versao_do_criterio_e_origem_da_classificacao.sql` põe na tabela as colunas
   `versao_do_criterio` e `origem`, obrigatórias, e a gravação recusa a versão que não está no arquivo do critério. O
   teste `tests/test_criterio_da_classificacao.py` reprova o texto mudado com a versão igual. A carga da leitura grande
   dos agentes de 12/12/2026 (7.609 linhas, 5.445 contratos, 72 em dúvida) vai no pacote, em
   `contato/dados/classificacao_da_passada_grande_2026-12-12.jsonl`, montada por
   `analises/classificacao_passada_grande_2026-12-13/monta_carga.py`: as 932 dúvidas relidas com o texto inteiro, as 430
   dúvidas do curso sobre uma tarefa feita com IA resolvidas pela frase do Ramon de 13/12/2026 ("Conta. Dependendo do
   teor, curso de IA completo, dependendo, sistema.") e o resto como o agente respondeu. Quem grava é
   `carregar_passada_grande`, em `contato/classificacao_do_contrato.py`, em lotes de 500, um por vez, sem regravar a
   linha que já existe. Na nuvem ela roda pela operação `carregar_classificacao` da função da migração
   (`contato/lambdas/migracao.py`), que o workflow da publicação chama por último, e ninguém a roda do Mac (o programa
   que enviava a carga do Mac saiu do repositório). Desde a leva grande de 13/12/2026 a operação roda
   `carregar_respostas_dos_agentes`, do mesmo arquivo de código, que lê a leitura grande e também o arquivo opcional
   `classificacao_da_leva_grande_2026-12-13.jsonl`, da mesma pasta do pacote: os pares que a fila da leitura ainda
   devolvia sem resposta (6.984 na exportação de 13/12/2026), lidos por agentes na assinatura com o mesmo roteiro, o
   critério `2026-12-13` e a origem `passada_grande`. Todos os arquivos presentes são conferidos antes da primeira
   gravação, o opcional que não está no pacote é pulado e sai em `arquivos_ausentes`, e a gravação continua sem regravar
   linha, então a resposta da pessoa (`pessoa_com_modelo_forte`) fica como está e o par que aparece nos dois arquivos
   fica com a resposta da leitura grande. Quem monta o arquivo da leva é o mesmo `monta_carga.py`, com
   `--leva <pasta saida> --entrada <pasta entrada>`, a partir da pasta de lotes que fica fora do repositório, e os
   testes são `tests/test_carga_da_classificacao.py` e `tests/test_monta_carga_da_leva.py`. No mesmo dia o catálogo `instancias/produtos.toml` ganhou os 8 termos
   largos da leitura grande que faltavam, e 9 termos que só casavam com palavra acompanhante passaram a casar largos,
   para a busca diária achar os mesmos contratos suspeitos da leitura grande. Os 10 termos da leitura grande que o
   catálogo guardava como `nao_entra` voltaram a valer em 13/12/2026, por decisão do Ramon ("Nada a ver. Pode manter."):
   eles acham o contrato, a situação do órgão lê a resposta deles, e o contrato achado sem resposta vale como dúvida
   ainda não lida. Para os termos novos acharem o contrato que já está gravado, a publicação refaz a busca sozinha,
   depois da carga das respostas: o trabalho `busca_dos_termos` do workflow chama a operação
   `refazer_busca_dos_termos`, que só roda quando o catálogo mudou (a linha "A busca refeita quando o catálogo muda"
   da seção 1.4). Os testes estão em `tests/test_carga_da_classificacao.py`. Desde 12/12/2026 a consulta da situação de cada órgão lê a tabela (a linha "A
   situação de cada órgão com cada produto" da seção 1.4), e o que ela ainda não faz está no item 26 da lista 2.

A ligação da compra com o mapa funciona assim hoje:

1. **À cidade.** O código da cidade vem em toda compra e casa com a tabela `municipio`.
2. **Ao órgão.** O CNPJ da compra casa com a tabela `orgao` quando o órgão está no mapa. Órgão estadual e federal não
   está no mapa. A ligação é por valor, sem chave entre as tabelas, porque o Portal publica compra de qualquer órgão.
3. **À prefeitura ou à Câmara.** Quem diz se o órgão é prefeitura ou Câmara é a coluna `tipo` da tabela `orgao`. O
   campo de poder que o Portal manda não resolve: nas 2.134 dispensas municipais de 03/12/2026, 1.560 vieram com o
   poder marcado como "não se aplica", 421 como executivo e 153 como legislativo.

### 1.4 O catálogo de produtos e a marca de produto

O catálogo é o arquivo `instancias/produtos.toml`, lido por `contato/config.py`. Em 08/12/2026 ele tem 27 produtos, em
dois grupos. Os 13 da venda por mensagem (12 ativos, e a Transitolândia desligada desde 07/12/2026) eram usados na
tabela das negociações e na trava de envio por produto, que saíram em 11/12/2026 com as 10 tabelas vazias
(migração 0012). As listas de cargos da trava ficaram em `contato/papeis.py`. Os outros 14
entraram em 08/12/2026 com `venda = false`: a captação conhece esses produtos, e a venda por mensagem não enxerga nem
oferece nenhum deles. Os 14 têm a Câmara como compradora. No mesmo dia a ouvidoria ganhou a Câmara como compradora, a
ata e a redação legislativa viraram duas entradas (`ata_legislativa` e `redacao_legislativa`), e o Processo Eletrônico
ficou como segundo nome do produto `protocolo`.

Desde 08/12/2026 cada produto carrega no catálogo os termos de busca dele, e o código marca qual publicação cita qual
produto. A marca olha o objeto da tabela `publicacao`. Nada liga o catálogo à tabela `compra`.

| Peça | O que faz | Onde fica |
|---|---|---|
| Os termos de cada produto | São 126 termos em 27 produtos. Os 111 de 08/12/2026 cobriam 25 produtos, e em 12/12/2026 entraram 15 pela aprovação da recomendação da oitava rodada da medição de termos: 6 no `crm` e 5 no `repositorio`, como produto (veredito `entra`), e 4 na `redacao_legislativa` como serviço feito por pessoas (`entra_com_condicao` com evidência `servico_de_gente`: "técnica legislativa", "minutas de projetos de lei", "elaboração de projetos de lei" e "assessoria legislativa"). Cada termo tem o veredito (`entra`, `entra_com_condicao` ou `nao_entra`), as outras grafias, as palavras acompanhantes (uma delas precisa estar no objeto), as palavras que excluem, o tipo de evidência e o motivo. São 52 com `entra`, 33 com `entra_com_condicao` e 41 com `nao_entra`. Todos estão com `conferido = false`, porque são sugestão de programa que o Ramon ainda não conferiu (item 13 da lista 2). | `instancias/produtos.toml`, na lista `termos` de cada produto. O cabeçalho do arquivo explica cada campo. |
| O carregador dos termos | Rodou uma vez, em 08/12/2026, e escreveu no catálogo os 14 produtos novos e os 111 termos, a partir dos arquivos da medição de termos, que ficam fora do repositório. Ele recusa escrever por cima do trecho que já gerou. Daí em diante o catálogo é editado à mão. | `scripts/carrega_termos.py` |
| O casamento | Compara o objeto da publicação com os termos sem acento, sem maiúscula e por palavra inteira (a sigla URA não casa com "procuradoria"). O termo com `nao_entra` fica escrito e não marca. Cada produto sai uma vez por publicação: fica o primeiro termo de evidência específica, e sem ele o primeiro na ordem do catálogo. | `contato/marca.py`, nas funções `ler_termos` e `casar` |
| A tabela da marca | Guarda uma linha por publicação e produto casado, com o termo que casou e o tipo de evidência copiado do termo: `especifico`, `pacote` (o produto como módulo de um sistema maior), `sem_ia` (a versão comum, sem inteligência artificial) ou `servico_de_gente`. A marca não tira órgão de lista nenhuma, ela só registra a evidência. Dos 85 termos que marcam, 69 são de evidência específica, 9 de pacote, 2 da versão sem IA e 5 de serviço de gente. | A tabela `contrato_potencial` nasce em `contato/migrations/0008_publicacao_produto.sql`, e a ficha dela está em `docs/banco_de_dados.md`. |
| A gravação da marca | Acontece junto com a gravação da publicação, para compra, contrato e ata, na mesma transação e num ponto de retorno próprio (SAVEPOINT). Quando a marca falha (catálogo malformado, tabela que ainda não existe, permissão que falta), o banco desfaz só a marca, a publicação é gravada assim mesmo e o erro volta no campo `erro_marca` da resposta. Gravar a publicação de novo atualiza a marca dela. | `contato/publicacao.py`, na função `gravar_com_marca`, que chama a função `gravar` de `contato/marca.py`. A operação `publicacoes.gravar` fica em `contato/lambdas/banco.py`. |
| A chave da marca | A variável `grava_marca` do Terraform vira `CARGA_GRAVA_MARCA` no leitor e nasce ligada. Desligada, o leitor manda `marcar = false` e a função do banco grava a publicação sem marca. Desligar é uma PR que troca o padrão da variável para `false`. Ela nasce ligada, diferente das outras duas chaves, porque com ela ligada o pedido do leitor é o mesmo de antes, o pacote novo da função do banco entra depois da mudança de banco número 8, e a marca que falha não impede a gravação. | `carga_mapa/terraform/variables.tf`, `carga_mapa/terraform/laco.tf` e a função `config_do_ambiente` de `carga_mapa/laco.py` |
| A conta da marca na rodada | O leitor soma, a cada rodada, as marcas gravadas, os lotes em que a marca falhou, as publicações desses lotes e o último erro. A conta sai no campo `marca` do resumo da rodada e numa linha do registro da função. A falha da marca não entra na lista de erros e não derruba a rodada. | `carga_mapa/publicacao.py`, no método `resumo_da_marca`, e `carga_mapa/laco.py`, na função `rodar` |
| O recálculo | Refaz a marca de tudo que já está gravado (compra, contrato e ata), em lotes de 2.000 publicações, a partir do objeto guardado e sem reler as fontes. Cada lote é uma transação que apaga as marcas das publicações do lote e grava as de agora, e por isso rodar de novo não duplica nada. Ele marca o que entrou antes de a marca existir, cobre a publicação cuja marca falhou e refaz as marcas quando um termo muda no catálogo. Ele pede o usuário dono do banco e recusa rodar sem o arquivo do catálogo. Com `so_copiadas`, ele passa só pelas compras copiadas da tabela antiga que nenhum leitor regravou e deixa a marca das outras publicações como está. | `contato/marca.py`, na função `recalcular`, e a operação `recalcular_marcas` de `contato/lambdas/migracao.py` |
| A busca refeita quando o catálogo muda | Desde 13/12/2026 a publicação refaz o recálculo sozinha quando o catálogo de termos do pacote é outro. A função guarda no banco a impressão (sha256) do catálogo cuja busca já terminou, o retrato desse catálogo (os termos com tudo o que decide a busca) e o ponto em que a busca parou (chaves `catalogo_de_termos.buscado`, `catalogo_de_termos.retrato_buscado` e `catalogo_de_termos.busca_em_curso` da tabela `identidade_do_banco_e_ponto_de_parada_de_cada_fonte`). Com a impressão igual, nada é lido nem gravado. Com a impressão diferente, a função compara o retrato guardado com o catálogo do pacote, descobre quais termos entraram, saíram ou mudaram, e refaz a busca só nas publicações cujo objeto traz uma grafia desses termos (o caminho curto). O banco procura o texto em fatias de 3.000 páginas da tabela `publicacao`, numa conexão só, e cada publicação achada é refeita com o catálogo inteiro. No fim, um comando só procura as linhas regravadas depois do começo da busca, porque a linha regravada muda de lugar na tabela. Na primeira vez, quando o banco não guarda catálogo buscado nenhum, a função parte do retrato inicial que vai no pacote (`contato/dados/retrato_inicial_do_catalogo.json`, versão `2026-12-13`): o catálogo da linha principal de 13/12/2026, mais o catálogo de antes da PR 97, em que 5 publicações ainda estavam. Esse retrato só vale quando a impressão escrita nele bate com o conteúdo e quando o banco é o que foi conferido (a instância e a data de criação da tabela de identidade). Sem retrato confiável, a função passa a base inteira, um lote de 2.000 por vez. Nos dois caminhos a chamada seguinte continua do ponto guardado, e um teste compara o resultado do caminho curto com o da base inteira numa amostra. O motivo e o `conferido` de um termo ficam fora da impressão. O workflow chama a função em trabalho próprio (`busca_dos_termos`), depois da carga das respostas, em cinco rodadas de até 9 chamadas. Para os termos que mudaram em 13/12/2026 (27 grafias), a varredura do caminho curto mediu 134 segundos de banco e achou 8.311 publicações para refazer, o que cabe em uma ou duas chamadas. A base inteira (2,22 milhões de publicações) pede cerca de duas horas e 31 chamadas, pela velocidade medida na busca feita à mão em 12/12/2026 (umas 300 publicações por segundo), e fica como reserva. A primeira busca, a partir do retrato inicial, leva 57 grafias: a varredura mediu 187 segundos de banco e achou 8.503 publicações, cerca de 4 minutos em duas chamadas. Em 13/12/2026 a base inteira da nuvem foi conferida com o catálogo da linha principal, só com leitura: das 2.232.128 publicações, 5 diferiam, todas sem um achado de termo da PR 97. A publicação seguinte espera esse trabalho terminar. | `contato/marca.py`, nas funções `impressao_do_catalogo`, `formas_que_mudaram`, `refazer_onde_mudou` e `refazer_se_o_catalogo_mudou`, a operação `refazer_busca_dos_termos` de `contato/lambdas/migracao.py`, o programa `scripts/aws/refaz_busca_dos_termos.py` e o workflow `.github/workflows/publica.yml`, com os testes em `tests/test_busca_dos_termos_refeita.py` |
| A permissão e o pacote | O usuário restrito da nuvem ganha leitura e escrita na tabela da marca, sem poder apagar. O zip da função do banco da venda leva o catálogo, porque é ela que grava a marca. O zip do partido não leva, e lá a marca não grava nada. | `carga_mapa/permissoes.py` e `scripts/aws/montar_pacote_lambda.sh` |
| A leitura do contrato potencial | O contrato potencial é a publicação que cita um produto do catálogo. A operação `contratos_potenciais.listar` da função do banco só lê: devolve uma linha por publicação e produto marcado, com o produto, o termo que marcou, o tipo de evidência, a etapa, o tipo do documento, o órgão, a cidade, o objeto, o valor e a vigência. Ela aceita filtro por produto e anda em páginas de até 500 linhas, pela chave que a página anterior devolveu. A operação `contratos_potenciais.contar` devolve quantas publicações a base tem por etapa e por tipo de documento (contrato, empenho, carta contrato) e quantos contratos potenciais há por produto, com a quebra por etapa e por tipo de evidência. | `contato/contrato_potencial.py`, com as duas operações em `contato/lambdas/banco.py` e os testes em `tests/test_contrato_potencial.py` |
| A comparação entre as duas tabelas de compra | A mesma compra do Portal foi gravada na tabela `compra` e na tabela `publicacao` de 08/12 a 10/12/2026, quando o leitor largou a antiga. A operação `compras.comparar_com_publicacao`, que contava quantas compras estavam nas duas tabelas e quantas só em cada uma, saiu em 10/12/2026 junto com a tabela antiga, apagada pela mudança de banco 0011. A 0011 só apaga quando toda compra da tabela antiga está na `publicacao`. | `contato/migrations/0011_apaga_compra.sql`. A mudança de banco 0010 (09/12/2026) copia para a `publicacao` as compras que só existem na `compra` (3.261 na medição daquele dia, todas de dispensa), sem apagar nem alterar a tabela antiga. A linha copiada traz só as colunas que a tabela antiga tem. Ela fica fora da conta do registro de leitura (`contar_do_dia`, em `contato/publicacao.py`) enquanto nenhum leitor a regrava, e por isso a conferência relê o dia dela quando ele sai da janela aberta e a releitura completa a linha pela mesma chave, se o Portal ainda lista a compra. A compra que o Portal não lista mais fica como copiada, e a marca de produto dela vem do recálculo só das copiadas (`recalcular_marcas` com `so_copiadas`). O programa que tirava o retrato dessas compras (`compras_so_na_tabela_antiga.py`, na pasta de contagens) saiu com a tabela antiga. |
| A situação de cada órgão com cada produto | A operação `situacao_do_orgao.consultar` da função do banco só lê e devolve uma linha por órgão e por produto, com uma de seis situações: tem, vence (o contrato acaba em até 120 dias), comprando agora, contrato vencido, sem evidência e não lido ainda. A situação é calculada a cada consulta e não fica guardada. O empenho conta como contrato, e a linha mostra o tipo do documento. O contrato em que o produto aparece só como módulo de um sistema maior, na versão sem inteligência artificial ou como serviço feito por pessoas (evidência `pacote`, `sem_ia` ou `servico_de_gente`) não define a situação: a linha é calculada sem ele e traz ao lado, enquanto esse contrato vale, o critério de prioridade baixa (`criterio_de_prioridade_baixa`), com o rótulo, o contrato e a situação em que o próprio contrato está. O contrato desses rótulos que já venceu deixa de gerar o critério. A consulta entrega o fato e não calcula prioridade. O nome de cada situação mora nas seis constantes do começo de `contato/situacao.py`. A compra aberta vale como comprando agora com qualquer rótulo. Desde 12/12/2026 a consulta lê também a classificação do contrato (tabela `classificacao_do_contrato_potencial`), pelo mesmo termo que achou o contrato, e só no contrato. O termo de busca é só a rede, e nenhum termo decide sozinho que o órgão tem o produto (13/12/2026 às 11:01:02: "Revisar tudo."). Por isso, desde 13/12/2026, o contrato ainda não lido (o par de contrato e produto sem linha na tabela) vale como dúvida, com qualquer rótulo do termo, e o campo `origem_da_duvida` separa os dois casos: `leitura_em_duvida` quando quem leu não teve certeza, e `objeto_ainda_nao_lido` quando ninguém leu. O contrato em dúvida, das duas origens, passa pelos mesmos filtros de data de qualquer contrato e leva a anotação de dúvida junto: o que venceu, foi cancelado ou rescindido conta para contrato vencido, e o que acaba em até 120 dias conta para vence (palavras do Ramon, 13/12/2026: "Contrato em dúvida que já venceu é contrato. Temos filtros de condições para isso: vencendo (120d), vencido, ordem de compra, etc., vamos usar eles. Mas se é dúvida dúvida mesmo, então entra na tabela como dúvida, uai."). O contrato em dúvida que vale por mais de 120 dias entra só como dúvida e não conta como tem, e por isso o órgão continua na lista alvo até a classificação final (12/12/2026 às 16:08:21: "E o modelo em dúvida continua na lista alvo até ser classificado."). Todo contrato em dúvida volta ao lado, em `contrato_em_duvida`, com a origem da dúvida, o palpite (vazio no contrato ainda não lido) e a situação do próprio contrato, sem virar critério de prioridade baixa, e as situações que ele define moram na constante `SITUACOES_QUE_O_CONTRATO_EM_DUVIDA_DEFINE`. O contrato lido sem dúvida como `modulo` ou `servico_de_pessoas` não define a situação e gera o critério de prioridade baixa com o rótulo da leitura, que passa na frente do rótulo do termo (09/12/2026 às 09:02:54: "Quando nosso produto aparece só como módulo de sistema maior, conta como não tem (não tem nosso sistema), mas com prioridade baixa.", e 12/12/2026 às 10:15:14: "Seis serviços feitos por pessoa entram no nosso alvo, só que com prioridade mais baixa."). O contrato lido sem dúvida como `fora` deixa de aparecer na linha, e o órgão fica na lista quando não tem outro contrato (palavras do Ramon, 13/12/2026: "Para mim é óbvio que curso sem IA, outro assunto e coincidência de palavra fica fora." e "E sim, o órgão fica na lista quando não tiver outro contrato, pq ele pode ter."). O lido sem dúvida como `produto_nosso` conta e segue o rótulo do termo: com o termo específico ele define a situação, e com o termo de pacote, sem IA ou serviço de gente ele gera o critério de prioridade baixa. A compra aberta vale como comprando agora também sem leitura nenhuma. Cada evidência e cada critério trazem `classificacao_do_contrato` e `classificacao_em_duvida`, o critério traz `origem_do_rotulo` (`termo` ou `classificacao`), a linha traz `contratos_em_duvida` e `contratos_ainda_nao_lidos`, e a contagem traz `com_contrato_em_duvida` e `com_contrato_ainda_nao_lido`. Enquanto a tabela da classificação estiver vazia, nenhum contrato dá "tem": medido em 13/12/2026, só de leitura, pelo `analises/contagens/conta_efeito_do_contrato_ainda_nao_lido.py`, das 405 linhas de órgão e produto que o termo sozinho punha em "tem" (341 órgãos), 382 ficam só com a dúvida (323 órgãos), 12 passam a "vence" e 11 a "contrato vencido", e outras 157 linhas que só tinham contrato de rótulo de pacote, sem IA ou serviço de gente passam a "vence" (93) ou a "contrato vencido" (64), porque esse contrato agora passa pelos filtros de data como dúvida. O peso de cada rótulo fica para a equação de prioridade, que é outra peça. A compra que o Portal suspendeu, revogou ou anulou não conta como comprando agora, em nenhuma modalidade, e a evidência mostra o nome que o Portal deu à situação da compra (`situacao_na_fonte`). O contrato do fundo de saúde, do fundo de assistência e do órgão de tipo `outro` com SECRETARIA ou FUNDO na razão social conta também para a prefeitura da mesma cidade, e a linha mostra quem assinou (CNPJ, nome, unidade e tipo). A consulta só responde pelos pares de produto e tipo de órgão do campo `quem_compra` do catálogo. O período conta como lido quando todo dia fechado dos últimos 365 dias da lista de contratos tem 98% ou mais do total do Portal no registro de leitura, e a resposta diz quais listas foram lidas (a dos contratos, a da dispensa e as cinco do leitor de hora em hora) e quantos dias cada uma tem inteiros. Os filtros são produto, situação, tipo de órgão, CNPJ, cidade, estado e critério de prioridade baixa, em páginas de até 500 linhas, cada linha com até 5 publicações que a explicam. A operação `situacao_do_orgao.contar` devolve quantos órgãos estão em cada situação, por produto e tipo de órgão, quantos deles têm o critério de prioridade baixa e quantos órgãos do mapa assinam pela prefeitura. Desde 15/12/2026 a consulta lê contrato de qualquer fonte da tabela `publicacao` (palavras do Ramon, 12/12/2026: "Se é contrato, tem que ficar na mesma tabela dos outros contratos, diferenciando por fonte."). O contrato rescindido com data vale como encerrado na data da rescisão (coluna `rescindido_em`). Quando a tabela `comparacao_do_contrato_com_outra_fonte` liga duas linhas como o mesmo contrato, vale a maior data de fim entre as cópias e o par conta como um contrato só, com as duas linhas mantidas na tabela (texto aprovado em 15/12/2026: "Quando as cópias discordam na data de fim, vale a maior."). A evidência traz `rescindido_em` e `copias_em_outra_fonte`. A regra do período lido continua medida nas listas diárias do Portal (`FONTE_DO_PERIODO_LIDO`). Desde 16/12/2026 o pedido que diz o órgão ou a cidade lê antes a lista das marcas de quem assina por eles (função `_cortes`), e o banco só abre essas publicações: na nuvem a consulta de um órgão e um produto levava 14 segundos, contra o limite de 15 da função do banco, porque abria a publicação de todas as marcas do país. A resposta é a mesma. O pedido do mapa inteiro, sem órgão nem cidade, e a operação `situacao_do_orgao.contar` continuam lendo todas as marcas. | `contato/situacao.py`, com as duas operações em `contato/lambdas/banco.py`, os índices em `contato/migrations/0009_situacao_do_orgao.sql` e os testes em `tests/test_situacao.py`, `tests/test_situacao_classificacao.py`, `tests/test_situacao_qualquer_fonte.py` e `tests/test_situacao_mesma_resposta.py` |
| A conferência de prorrogação | O contrato prorrogado não volta à lista por data de publicação. A operação `prorrogacoes.a_conferir` devolve os contratos marcados com produto, sem cancelamento, com o fim da vigência até 120 dias à frente ou já passado há no máximo 12 meses. O programa da conferência relê cada um no Portal, com a página do contrato e a lista de termos dele, e a operação `prorrogacoes.gravar` guarda o fim de vigência achado, quantos termos existem e se há rescisão na tabela `publicacao` (nas 5 colunas da conferência, desde a migração 0013 de 11/12/2026). A consulta da situação usa a data mais distante entre a da publicação e as da conferência, e a rescisão conta como contrato vencido. O contrato conferido volta à fila 7 dias depois, enquanto continuar perto do fim. Na nuvem, a função `carga-mapa-conferencia-prorrogacao` roda a conferência uma vez por dia, às 08:45 de Brasília, pelo relógio dela (até 11/12/2026 era às 04:30, e o Portal respondeu HTTP 503 das 04:00 às 04:53 nos 7 dias de 05/12 a 11/12/2026, e até 13/12/2026 era às 05:15, quando o leitor de 15 minutos ficou sem conexão com o Portal das 04:39 às 07:54. Às 08:45 ela cruza com a chamada das 08:40 da reserva nos dias em que a reserva ainda tem página a ler), e para no teto de 120 pedidos ao Portal por rodada (60 contratos), que é a variável `pedidos_conferencia_prorrogacao`. Desde 13/12/2026 o pedido que cai por rede ou por erro do Portal (5xx) ganha uma segunda tentativa, e só uma, 6 s depois, e a recusa do Portal (403, 429 ou resposta 200 que não é JSON) para a rodada sem segunda tentativa. A linha de log da rodada traz, em `falhas`, a chave de cada contrato sem resposta, o pedido que falhou (contrato ou termos), o código da última resposta (0 é rede fora) e as tentativas feitas, porque a rodada de 12/12/2026 deixou 18 contratos sem resposta e a de 13/12/2026 conferiu 0 de 60 sem o log dizer o código nem o contrato. A segunda tentativa conta no teto, e o contrato que precisou dela pode levar a rodada até 2 pedidos acima dele. A conferência das compras abertas, que usa os mesmos pedidos, ganhou a mesma segunda tentativa e a mesma lista `falhas`. A variável `conferencia_prorrogacao_ligada` desliga o relógio. A rodada não usa cursor nem o registro de leitura, então não disputa nada com o leitor de 15 minutos, com a reserva nem com o robô de histórico. | `contato/prorrogacao.py` (a fila e a gravação), `carga_mapa/prorrogacao.py` (a leitura do Portal e a entrada `handler`), `carga_mapa/terraform/prorrogacao.tf` (a função e o relógio), a tabela em `contato/migrations/0009_situacao_do_orgao.sql`, a permissão em `carga_mapa/permissoes.py` e os testes em `tests/test_prorrogacao.py` O alarme `carga-mapa-conferencia-prorrogacao-com-erro` liga quando a função termina com erro uma vez em 1 hora. Até 13/12/2026 a janela era de 24 horas, e o alarme ficava ligado o dia inteiro depois de um erro, sem avisar do erro seguinte. |
| A conferência das compras abertas | Desde 10/12/2026 a mesma função da conferência de prorrogação relê, uma vez por dia, a situação das compras que ainda aceitam proposta e têm marca de produto (18 em 10/12/2026). O leitor grava a situação no dia em que lê a compra, e a que o órgão suspendia, revogava ou anulava depois continuava contando como aberta. A operação `compras_abertas.a_conferir` devolve a fila, cada compra custa um pedido ao Portal na rota de uma compra só, e a operação `compras_abertas.gravar_situacao` troca as colunas `situacao`, `cancelada` e `atualizado_em` só da compra que mudou. Nenhuma linha é apagada. A compra suspensa continua na fila, e por isso a retomada pelo órgão volta a contar. A rodada cobre só parte da fila (21 de 53 em 10/12/2026), e o rodízio pela hora da última gravação da linha faz a rodada seguinte continuar de onde a anterior parou. Compra que o Portal não devolve e pedido sem resposta não mudam nada. | `contato/compra_aberta.py`, `carga_mapa/prorrogacao.py` (`conferir_compras_abertas`), com as operações em `contato/lambdas/banco.py` e os testes em `tests/test_compra_aberta.py` |
| As dúvidas da classificação para a pessoa | Desde 13/12/2026 (passo 5 do desenho da classificação, decisão 987 do registro do Escritório) o contrato que o modelo leu e deixou em dúvida sai todo dia num arquivo que a pessoa baixa, e a resposta dela volta para a tabela `classificacao_do_contrato_potencial`. A rodada (`carga_mapa/duvidas.py`) anda de carona na função da conferência de prorrogação, às 08:45, com a chave `duvidas_da_classificacao_ligadas` do Terraform, e não abre o banco. A saída pede a operação `classificacoes.duvidas_abertas` da função do banco (`contato/duvidas_da_classificacao.py`, `abertas`) e grava em `estado/duvidas_da_classificacao/abertas/dt=AAAA-MM-DD/lote_NN.jsonl` do bucket da carga lotes de 300 linhas no formato que a pessoa já usou na leitura grande (id `produto|termo|chave`, produto, termo, órgão e objeto), mais a fonte, a versão do critério e a resposta do modelo, com o `INDICE.json`, que leva o texto do critério e diz como responder. O objeto sai sem CPF e sem e-mail. A volta lê cada arquivo `.jsonl` que a pessoa põe em `estado/duvidas_da_classificacao/respostas/` e manda as linhas para a operação `classificacoes.resolver_duvidas` (`resolver`, no mesmo arquivo), que grava pela mesma gravação da operação `classificacoes.gravar`, com a origem `pessoa_com_modelo_forte` e a versão do critério da resposta, só no par que já está na tabela. A tabela tem uma linha por contrato, produto e termo, então a resposta da pessoa troca a do modelo, e a linha como estava antes fica no recibo do arquivo (`estado/duvidas_da_classificacao/recibos/<nome>.<etag>.json`) e no lote do dia em que a dúvida saiu. O arquivo com recibo não é lido de novo, e o arquivo recusado fica sem recibo e faz a rodada terminar com erro. Nada disto foi publicado: a rodada ainda não rodou na nuvem, e o acesso da pessoa a essa pasta do bucket não foi conferido. Desde o PR do conserto do cartão 1 (13/12/2026, também sem publicar): a dúvida só chega à pessoa depois de o modelo forte também não decidir (a segunda leitura, mais abaixo), e a que ainda espera o modelo forte é contada no índice. Com dúvida aberta, a rodada publica um e-mail com a lista e o passo a passo num tópico próprio do SNS (`carga_mapa/terraform/duvidas.tf`), para o endereço do segredo `EMAIL_DAS_DUVIDAS` do repositório ou, sem ele, o dos alarmes. A lista que não cabe na mensagem sai cortada, e o e-mail diz quantas ficaram só no arquivo. O e-mail que não sai e a pasta do dia sem arquivo com dúvida aberta viram erro da função. O arquivo de respostas com mais de 500 linhas é gravado inteiro, com o recibo dizendo até onde chegou. A dúvida que a pessoa devolve como dúvida sai do arquivo diário, e o órgão continua sinalizado. O passo a passo da pessoa está em `docs/runbook.md`, e o teste de ponta a ponta usa um S3 simulado: o acesso da pessoa ao bucket de verdade e a entrega do e-mail continuam sem conferência na nuvem. Desde 14/12/2026 (decisão do Ramon às 09:01: "Quero link com arquivo xlsx no Google Sheets, em que é possível digitar a classificação em uma linha na planilha.", também sem publicar) a pessoa responde numa planilha do Google, e a conversa com ela mora em `carga_mapa/planilha_das_duvidas.py`, só com a biblioteca padrão. A cada rodada, depois da volta por arquivo, a rodada lê na aba "Dúvidas abertas" as linhas com "Sua classificação" preenchida, grava cada uma pela mesma operação `classificacoes.resolver_duvidas`, com o modelo `pessoa` e o recibo em `estado/duvidas_da_classificacao/recibos/planilha_<hora>.json`, acrescenta as gravadas na aba "Respondidas" com a data e regrava a aba das abertas só com o que continua aberto. "continua dúvida" grava a linha em dúvida, e o valor fora da lista não é gravado, fica na aba e entra nos avisos do resumo. A chave da conta de serviço do Google vem do parâmetro cifrado `/contato/venda/google_planilhas_conta_de_servico`, lido em tempo de execução pelo papel do laço (regra `LeAChaveDaPlanilhaDasDuvidas` em `carga_mapa/terraform/laco.tf`), e o Terraform não cria o valor. Sem o parâmetro, ou com a planilha sem responder, a rodada não falha: segue com os lotes e os arquivos e avisa no resumo. O e-mail ficou curto (a contagem, o link da planilha e como responder), sem a lista e sem caminho de arquivo, e só sai quando a aba foi regravada na rodada. O evento `{"op": "duvidas"}` da função da conferência roda só as dúvidas, sem pedido ao Portal. Os testes usam uma API do Google simulada: a planilha de verdade ainda não foi lida nem gravada pela função, e em 14/12/2026 a conta de serviço recebeu 403 ao ler a planilha, então falta compartilhá-la com a conta. Testes em `tests/test_duvidas_da_classificacao.py`. |
| Os órgãos com potencial de compra, na planilha | Desde 14/12/2026 (decisão do Ramon do mesmo dia: "A entrega dos órgãos potenciais deve acontecer por planilha, assim como as dúvidas") a lista dos órgãos com potencial sai todo dia na aba "Órgãos com potencial" da mesma planilha do Google das dúvidas. A regra de quem ainda não tem o produto mora num lugar só, a constante `SITUACOES_EM_QUE_O_ORGAO_JA_TEM` de `contato/situacao.py`: só a situação tem tira o produto da lista do órgão, e o contrato em dúvida não conta como tem. A consulta da situação devolve essa regra no campo `ainda_nao_tem` de cada linha, e a operação nova `situacao_do_orgao.orgaos_com_potencial` da função do banco (`contato/lambdas/banco.py`, função `orgaos_com_potencial` de `contato/situacao.py`) usa a mesma função e devolve uma linha por órgão, com os produtos que ele ainda não tem e, entre esses, os de contrato vencido, os que vencem em até 120 dias, os de compra aberta e os em dúvida. O órgão sem contrato nenhum entra com todos os produtos vendidos ao tipo dele, e o órgão que tem todos sai. A operação só lê, anda em páginas pela ordem do CNPJ (1.000 órgãos por padrão, 2.000 no máximo) e lê, por página, primeiro os órgãos e depois os contratos e compras só desses órgãos, pela lista das marcas de quem assina por eles (a mesma da consulta da situação, desde 16/12/2026), porque a consulta da situação sem filtro de produto passa dos 15 segundos da função do banco na nuvem (medido em 14/12/2026). A rodada da aba (`carga_mapa/orgaos_com_potencial.py`) anda de carona na função da conferência de prorrogação (`carga_mapa/prorrogacao.py`), às 08:45, depois das dúvidas e antes das conferências, com a chave `orgaos_com_potencial_ligados` do Terraform. Ela junta as páginas, põe as linhas em quatro grupos (decisão do Ramon de 14/12/2026, "3- aba inteira": primeiro o órgão com algum sistema de contrato vencido, depois o que tem contrato que vence em até 120 dias, depois o que tem dúvida, e por último o órgão sem contrato conhecido, com ordem alfabética de estado, município e órgão dentro de cada grupo) e reescreve a aba inteira, com oito colunas: Órgão, Tipo (Prefeitura, Câmara ou Outro, com o tipo do mapa entre parênteses), Município, Estado, Sistemas que ainda não tem, Contrato vencido, Vence em até 120 dias e Em dúvida. A aba é só de leitura para a pessoa: o programa nunca lê os valores dela, e o que for digitado ali some na rodada seguinte sem chegar ao banco. A falha ao escrever a aba não mexe no resumo das dúvidas nem para as conferências: ela entra no campo `orgaos_com_potencial.erro` do resumo e a função termina com o erro `AbaDosOrgaosNaoEscrita`, que o alarme da função já vigia. A lista que não foi lida inteira no tempo reservado (do segundo 120 ao 270 da função) não é escrita, e a aba fica como estava. O corte que deixa só os órgãos com contrato vencido, que vence, compra aberta ou dúvida é um parâmetro desligado (`orgaos_so_com_contrato_ou_compra` do Terraform, `so_com_contrato_ou_compra` da operação). O evento `{"op": "orgaos"}` roda só a aba. A aba ainda não foi escrita na planilha de verdade: os testes usam o Postgres de teste e uma API do Google simulada, e o número de linhas e o tempo na nuvem só se medem depois da publicação. Testes em `tests/test_orgaos_com_potencial.py`. |
| Os alarmes dos programas agendados de leitura | Desde 10/12/2026 os cinco programas agendados que leem o Portal têm alarme sobre os erros da função, e todo alarme manda e-mail pelo tópico `carga-mapa-alerta` quando liga. Os três que já existiam (leitor de 15 minutos, leitor de pregão, concorrência e inexigibilidade, e conferência de prorrogação) não tinham ação. Os dois novos toleram a queda isolada do Portal: o do robô de histórico liga com 3 rodadas com erro ou mais por hora em 2 horas seguidas, e o da reserva liga com 2 chamadas com erro ou mais por hora em 2 das últimas 6 horas. Desde 15/12/2026 (ainda sem publicar) o do leitor de 15 minutos usa a mesma conta do robô de histórico, 3 rodadas com erro ou mais por hora em 2 horas seguidas: antes bastava 1 hora, e a queda do Portal de madrugada ligou o alarme em 14/12/2026 às 04:39 e em 15/12/2026 às 04:40, com 1 e-mail em cada dia. O tópico aceita publicação do CloudWatch só para alarme desta conta com o nome começando pelo prefixo. Desde 12/12/2026 o banco `contato-venda` tem três alarmes de carga, depois do incidente das 14:47 às 15:01 (o banco fechou conexões às 14:58): `carga-mapa-banco-cpu-alta` (CPU média de 25% ou mais em 3 de 4 períodos de 5 minutos, contra 4 a 5% num dia normal), `carga-mapa-banco-conexoes-altas` (12 conexões ou mais em 2 de 3 períodos, contra até 10 na carga pesada normal e 16 no incidente) e `carga-mapa-banco-credito-de-cpu-baixo` (saldo de crédito de CPU abaixo de 100, contra 264 a 288 normal e 0 às 14:43 do incidente). Os três mandam e-mail ao ligar e ao voltar ao normal, pelo mesmo tópico. Nenhum dos três olha memória. Desde 13/12/2026 há um quarto, o `carga-mapa-banco-memoria-baixa`: ele liga quando a memória livre do banco fica abaixo de 50 MB (52.428.800 bytes) por 10 minutos, medidos pelo máximo de 2 períodos seguidos de 5 minutos, e manda e-mail ao ligar e ao voltar ao normal. O banco tem 1 GB, reiniciou em 12/12/2026 às 14:56 com 58 MB livres, e depois do reinício fica entre 119 e 153 MB. Antes do reinício ele já vivia abaixo de 80 MB (216 dos 288 períodos de 5 minutos de 09/12, 273 de 10/12, 138 de 11/12 e 98 de 12/12), e 80 MB tocaria quase todo dia nesse nível, por isso o limite ficou em 50 MB (medido em 13/12/2026). Com ele a pasta tem 9 alarmes, e a faixa gratuita do CloudWatch cobre 10. Desde o PR do conserto do cartão 1 (13/12/2026, ainda sem publicar) mais quatro funções têm alarme de erro (`carga-mapa-lote-modelo`, `carga-mapa-migracao`, `contato-venda-banco` e `contato-venda-porta`), num bloco só de `alerta.tf`. A pasta passa a ter 14 alarmes, 4 acima da faixa gratuita, a US$ 0,10 cada por mês. | `carga_mapa/terraform/alerta.tf`, `laco.tf`, `historico.tf`, `outras_modalidades.tf`, `prorrogacao.tf` e `banco_alarmes.tf` da mesma pasta, com os testes em `tests/test_alarmes.py` |
| O teto de conexões do banco e a carga à mão em um lote por vez | Desde 13/12/2026 o banco `contato-venda` tem duas defesas contra a carga em paralelo que o reiniciou em 12/12/2026 às 14:56 (oito cadeias de 500 linhas ao mesmo tempo, 16 conexões e 58 MB livres). A primeira mora no código que dispara a carga feita à mão: os quatro programas de ondas só aceitam 1 na opção de paralelismo (`--trabalhadores`, `--simultaneas` e `--pistas`, que nasciam em 6, 5 e 3) e param antes da primeira chamada com outro número, e cada chamada à função espera a vez numa trava de arquivo na pasta do usuário, que vale entre as linhas de execução do programa e entre dois programas abertos no mesmo Mac. O `DestinoLambda` da carga do Tribunal passa pela mesma trava. Ela não alcança a chamada feita de outra máquina nem o `aws lambda invoke` digitado direto, e para esses casos existe a segunda defesa, no próprio banco: a operação `migrar` da função da migração, que a publicação chama, põe no usuário `contato_lambda` o teto de 10 conexões (`ALTER ROLE ... CONNECTION LIMIT 10`), e o Postgres recusa a nona com "too many connections for role". Esse usuário é o da função `contato-venda-banco`, do contêiner das cargas diária e mensal e do dbt. O dono (`contato_admin`) fica sem teto, e o banco inteiro aceita 79 conexões. A rotina agendada usou até 4 conexões de 29/11 a 13/12/2026 (3 do contêiner do fluxo diário das 06:00 e 1 da função), e a conta chega a 7 se o leitor de 15 minutos, o robô de histórico, o leitor de pregão e o relógio da comparação do Tribunal se cruzarem com o fluxo diário. Cada chamada simultânea acorda uma cópia da função com a conexão dela, e a cópia parada segura a conexão por alguns minutos, então várias leituras à mão ao mesmo tempo também gastam o teto. O teto só passa a valer depois da publicação que rodar a operação `migrar`. | `contato/um_lote_por_vez.py`, `carga_mapa/permissoes.py` (`TETO_DE_CONEXOES`, na função `aplicar`), `analises/tce_mg_carga_em_ondas.py`, `analises/tce_mg_comparacao_em_ondas.py`, `analises/recalculo_marcas_em_ondas.py`, `analises/recalculo_dos_termos_novos.py`, `contato/tce_mg.py` (`DestinoLambda`), com os testes em `tests/test_um_lote_por_vez.py` e `tests/test_banco_restrito_carga.py` |
| As contas de prova em fatias | Desde 15/12/2026 as duas contas de prova da tabela comum andam em fatias pela chave primária, em vez de ler a tabela inteira num pedido: `contratos.contar_por_fonte` (a `publicacao` por fonte e etapa, e as comparações entre fontes) e `termos_do_contrato.contar`, com a `contratos_do_tribunal.contar_termos` por cima. O motivo: em 15/12/2026 a conta da `publicacao` inteira foi cortada pelo banco aos 12 segundos, depois que a tabela recebeu 610.383 contratos de uma fonte, e a mesma contagem em pedaços pela chave respondeu em até 1,94 segundo por pedaço. Cada pedido lê lotes de 5.000 linhas (campo `limite`, até 50.000), para de abrir lote aos 4 segundos, tem cada leitura cortada aos 5 segundos e devolve `proxima`, que volta em `depois_de` no pedido seguinte. `python -m contato.tce_mg contar` (com `--fonte` e `--lote`) e `python -m contato.tce_mg termos` (com `--lote`) somam as fatias e imprimem a mesma resposta de antes. A peça comum não sabe o nome de tabela nem de fonte. Nenhuma migração entrou. Em 15/12/2026 o código não foi publicado nem provado na nuvem, e o tamanho do lote ainda não foi medido lá. | `contato/contagem_em_fatias.py`, `contato/contrato_entre_fontes.py`, `contato/termo_do_contrato.py`, `contato/tce_mg.py`, `contato/lambdas/banco.py` e `tests/test_contagem_em_fatias.py` |
| As duas medições só de leitura | Desde 10/12/2026 a função do banco tem duas operações que só leem e não pegam a trava de escrita. A operação `contratos.atraso_de_publicacao` devolve o histograma dos dias entre a assinatura e a publicação dos contratos, e a operação `orgaos_municipais.por_tipo` devolve os órgãos da esfera municipal por poder e tipo, com contratos e contratos marcados por produto. Cada pedido lê uma fatia, com teto de 12 segundos por leitura, porque uma passada inteira da tabela `publicacao` leva uns 11 segundos contra o limite de 15 da função. A tabela `publicacao` não tem campo de natureza do órgão, e o tipo vem do mapa de órgãos ou de palavra do nome. O programa `scripts/mede_base.py` pede as fatias e soma. | `contato/medicao.py`, `scripts/mede_base.py`, com as operações em `contato/lambdas/banco.py` e os testes em `tests/test_medicao.py` Desde 11/12/2026 há uma terceira, a operação `contratos.contar_por_termo`: para cada termo de busca do catálogo ela conta, numa fatia da chave do contrato, quantos contratos o termo acha pela mesma regra de texto da marca de produto (inclusive o termo com veredito `nao_entra`), quantos são de prefeitura e de Câmara, e devolve 10 exemplos sorteados com semente fixa. O programa `analises/contagens/analise_termos.py` soma as fatias e escreve o arquivo que o Ramon julga termo por termo. |
| Os testes | Cobrem o casamento, a leitura do catálogo de verdade, a gravação no banco de teste, a falha da marca que não impede a publicação, a chave e o recálculo em lotes. | `tests/test_marca.py` |

**Como o recálculo roda na nuvem.** Ele usa o mesmo caminho da mudança de banco: a função `carga-mapa-migracao`, que
fica dentro da rede privada e abre o banco com o usuário dono. Um administrador com permissão de chamar a função roda:

```bash
aws lambda invoke --function-name carga-mapa-migracao --cli-binary-format raw-in-base64-out \
  --cli-read-timeout 330 --payload '{"op": "recalcular_marcas"}' resposta.json
```

A resposta traz `publicacoes` (quantas leu), `marcas` (quantas gravou), `fim` e `proxima`. A função para de abrir lote
a um minuto do limite de 300 segundos dela. Enquanto `fim` vier `false`, o comando roda de novo com a chave devolvida,
por exemplo `{"op": "recalcular_marcas", "depois_de": ["pncp", "<chave>"]}`. O campo `so_copiadas`, com `true`, faz a rodada passar só
pelas compras copiadas da tabela antiga que nenhum leitor regravou. O campo `maximo` limita as publicações de
uma chamada. Desde 13/12/2026 a publicação chama a operação `refazer_busca_dos_termos`, sem argumento, quando o
catálogo muda, e o comando acima fica para o conserto feito por um administrador. Em 13/12/2026 a base da nuvem
estava no catálogo da linha principal, salvo 5 publicações (conferência só com leitura, na base inteira), e a
primeira busca deste código parte desse catálogo pelo caminho curto (item 2 da lista 2).

### 1.5 Outros programas que leem o Portal Nacional, fora da base de contratos

| Peça | O que faz | Onde fica |
|---|---|---|
| O leitor das assinaturas dos editais | Para cada prefeitura, baixa o edital mais recente e lê quem assina e o e-mail de licitação. Grava pessoa e canal de contato, e não grava compra nem contrato. Desde 14/12/2026 para de pedir na primeira recusa do Portal (HTTP 403 ou 429), sem nova tentativa, e a janela da consulta que não foi lida fica gravada na linha `pncp_assinatura.consulta` da tabela `identidade_do_banco_e_ponto_de_parada_de_cada_fonte`, para a rodada seguinte começar por ela. | `contato/fontes/pncp_assinatura.py` e `contato/jobs/carga_pncp_assinatura.py` |
| Os preços já praticados | Busca contratos assinados na busca pública do Portal, pelos termos de cada sistema, para a planilha de preço das Câmaras. Grava um arquivo fora do repositório e não grava no banco. | `contato/precos/praticados.py` |

### 1.6 O ramo local de 02/12/2026, fora da linha principal

No Mac existe o ramo `captura/banco-contratos` (commit `ffc5ffd`), com a mudança de banco número 6 (três tabelas e uma
consulta guardada) e 4 testes. Ele nunca foi enviado ao GitHub nem aplicado em banco nenhum. O desenho de 08/12/2026
aproveita esse ramo com seis ajustes. A mudança de banco número 6 da linha principal é outra, a de 08/12/2026
(`contato/migrations/0006_publicacao.sql`), e o arquivo de mesmo número desse ramo não entra junto com ela.

### 1.7 A publicação na nuvem pelo GitHub

Desde 08/12/2026 a publicação na AWS sai do GitHub a cada mudança que entra na linha principal, sem login no Mac e
sem senha nem chave guardada. O GitHub troca o token de cada execução por uma credencial temporária da AWS (o vínculo
OIDC), e o papel que ele assume só aceita este repositório na branch principal.

| Peça | O que faz | Onde fica |
|---|---|---|
| O workflow de publicação | Roda a cada push na linha principal, fora a mudança só de documento ou de teste. Ele gera a etiqueta (a versão do pacote mais 7 caracteres do commit), monta a imagem do leitor para arm64 e manda para o registro de imagens, monta o zip das funções do contato, roda o plano do Terraform, passa o plano pela trava e aplica o mesmo plano. Depois do apply ele chama a função da migração, que para a publicação quando responde com erro, depois troca o pacote da função do banco pelo mesmo zip, e por último chama a operação `papel_de_consulta` da mesma função da migração, que refaz o papel só de leitura da consulta livre (`contato_consulta`) com as tabelas de agora. Desde 11/12/2026 esse papel não pede mais comando de administrador. Um segundo trabalho guarda o zip como artefato. | `.github/workflows/publica.yml` |
| A função da migração | Mora dentro da rede privada da nuvem, no mesmo lugar da rede que a função do banco, e é a única peça que abre o banco com o usuário dono. A operação `migrar` aplica as mudanças de banco que o pacote traz e que ainda faltam, e concede ao usuário restrito as permissões da carga. A operação `estado` só lê: devolve a versão do banco e quantas linhas cada tabela tem. O pacote que traz a mudança de banco de 02/12/2026 do ramo pausado é recusado antes de abrir o banco. A URL do dono fica na variável de ambiente da função, gravada do Mac por um administrador. O Terraform não escreve essa variável, mas lê a função a cada plano, então o valor fica também no estado dele, no bucket privado e criptografado, ao alcance do papel do GitHub. | `contato/lambdas/migracao.py`, `carga_mapa/terraform/migracao.tf` e `scripts/aws/segredo_migracao.sh`, com os testes em `tests/test_lambda_migracao.py`. Na nuvem ela se chama `carga-mapa-migracao`. O zip sai de `scripts/aws/montar_pacote_lambda.sh`, que leva junto o `carga_mapa/permissoes.py`. |
| A trava da destruição | Lê o plano em JSON e reprova o que apaga ou substitui recurso. Com ela reprovada o apply não roda. A única substituição que passa é a revisão nova da definição de tarefa do contêiner. | `scripts/aws/trava_destruicao.py`, com os testes em `tests/test_trava_destruicao.py` |
| O estado do Terraform | Fica num bucket do S3 só dele, privado, criptografado e com versionamento, e a trava do estado é um objeto ao lado dele. Até 08/12/2026 o estado ficava num arquivo do Mac. | O backend está em `carga_mapa/terraform/versions.tf`, e o bucket nasce em `infra/github/main.tf`. |
| Os tetos de permissão | Três políticas `captacao-teto-*` que a AWS confere por cima de todas as outras: a do papel da publicação, a dos papéis da carga e a do usuário dos agentes. Com elas a publicação aplica a pasta `infra/github` (plano, trava e apply, antes da carga) e muda a própria política e a dos agentes por PR, sem alcançar usuário, chave, faturamento, rede nem os próprios tetos, e de banco só cria e muda a instância `compras-piloto` (18/12/2026, ainda não aplicado). Para caber no limite da AWS, o teto da publicação ficou sem os rótulos `Sid` e sem o bloco que repetia o veto aos tetos, que o bloco das políticas do projeto já cobre. O administrador aplicou os tetos em 11/12/2026 às 21:36. Em 12/12/2026 o teto dos agentes e a política `agentes-modelo-de-linguagem` ganharam as três ações da loja da AWS (AWS Marketplace) que a primeira chamada a um modelo de terceiro exige, só quando o pedido chega à loja pelo Bedrock. Essa subida do teto está declarada e ainda não aplicada: o administrador a aplica com o segundo comando do `infra/github/README.md`, antes de a PR ser publicada. Ainda em 12/12/2026 o teto dos serviços ganhou as duas ações do Bedrock que o lote do modelo de linguagem pede e que a lista dele não cobria (`CreateModelInvocationJob` e `StopModelInvocationJob`). Essa subida também espera o administrador, com o comando único da PR 103, que traz a mesma mudança (seção "O comando do administrador para as duas permissões" do `infra/github/README.md`), antes da publicação. | `infra/github/teto.tf`, a pasta `infra/github/tetos`, a política `cercado` do `infra/github/main.tf` e `tests/test_teto_de_permissoes.py` |
| O vínculo com o GitHub | O provedor OIDC, o papel que o workflow assume e as três políticas dele: o estado e as imagens, a leitura que o plano pede, e a escrita só em recurso com o nome da carga. O papel não apaga recurso e não muda rede, bucket nem o próprio papel. É um Terraform à parte, que só roda no Mac, com login de administrador. A mesma pasta declara a leitura que falta ao usuário `agentes-captacao` (o perfil `agentes` da linha de comando) para conferir a carga: uma política em linha só de leitura, em `infra/github/agentes.tf`, que o administrador aplica uma vez. O papel confere o sujeito imutável do token, que traz o número do dono e o do repositório ao lado dos nomes. | `infra/github/main.tf`, com o passo a passo em `infra/github/README.md` |
| A proteção do que guarda dado | O bucket de dados e o bucket do estado recusam o plano que os apaga. O banco `contato-venda` não está no Terraform: ele tem a proteção contra exclusão ligada na própria AWS, e o papel do GitHub não tem permissão nenhuma sobre ele. O banco do piloto de compras (`compras-piloto`) está no Terraform com a proteção contra exclusão, e nem a política nem o teto da publicação têm ação que apague banco ou cópia. | `carga_mapa/terraform/main.tf` e `infra/github/main.tf` |
| A publicação e a conferência num comando só | Recebe o número da PR. Confere a CI com o `scripts/espera_ci.py` e faz o squash merge (a PR que já entrou pula esse passo sozinha, e a opção `--sem-merge` recusa o merge). Espera a rodada do workflow de publicação do commit, imprime o link e lê no log quantos recursos o Terraform criou, mudou e destruiu. Destruição acima do esperado falha. Depois espera a primeira rodada do leitor que começou depois da publicação e confere o resumo dela: 0 falhas, nenhum erro, menos de 600 segundos e o campo `marca` sem erro. Por último mostra as linhas das tabelas `compra`, `publicacao`, `contrato_potencial` e `progresso_da_leitura_por_data_e_fonte` antes e depois, lidas pela operação `estado` da função da migração. Sai com 0 quando tudo passou, com 1 em qualquer falha (com o link da rodada e o caminho para desligar a chave) e com 2 quando nenhum perfil da AWS responde. Nesse último caso ele faz a parte do GitHub e avisa que a conferência na nuvem ficou sem fazer. Não imprime senha nem endereço de banco, e usa só a biblioteca padrão, o `gh` e o `aws`. | `scripts/publica.py`, com os testes em `tests/test_publica.py` |
| O porteiro da publicação | Desde 13/12/2026 o comando da publicação confere sozinho, entre a CI verde e o merge, se dá para publicar agora. Desde 14/12/2026 ele só espera na PR que muda o formato do banco, a que toca um arquivo de `contato/migrations` (a migração de volta inclusive): a PR que não toca essa pasta segue direto para o merge, sem ler relógio, registro nem outra publicação, e na dúvida sobre a lista de arquivos da PR (ausente, vazia, com item sem caminho ou com 100 arquivos ou mais) ele espera como antes. A saída do comando diz em uma linha qual caminho a PR tomou e por quê. Na PR que espera, ele espera quando outra publicação está rodando, quando um relógio ligado da carga tem rodada em andamento (linha START sem a linha REPORT no registro da função) e quando a próxima rodada cairia no trecho em que a publicação troca o código: de 60 a 200 s depois do merge, e até 350 s na PR que mexe num arquivo da imagem das fontes. A próxima rodada do relógio de ritmo fixo é o último começo lido mais o período, e a do relógio de horário sai da expressão dele. Antes disso a regra era seguida à mão: publicar logo depois de uma rodada do leitor (minutos 08, 23, 38 ou 53), nunca no minuto 47, com espera de até 15 minutos. Sem perfil da AWS o merge da PR que espera não sai, e o `--sem-porteiro` volta ao que era. O porteiro não vê a carga diária das 06:00 nem as mensais, que rodam no Fargate. | `scripts/porteiro_leitores.py`, chamado pelo `scripts/publica.py`, com os testes em `tests/test_porteiro_leitores.py` e `tests/test_publica.py` |

**Como publicar num comando só.** O programa roda no Mac, de dentro da pasta do repositório, com o número da PR:

```bash
python3 scripts/publica.py 60
```

A opção `--perfil` escolhe o perfil da AWS (o padrão é `agentes`, desde 11/12/2026), a `--sem-merge` confere uma PR que já entrou,
e os prazos saem de `--teto-publicacao`, `--teto-rodada` e `--intervalo`, em segundos. Em 09/12/2026 ele conferiu a
publicação da PR 60 depois do merge, com o perfil `agentes`.

O programa não usa o login do administrador (o perfil `ramon-admin`, que vence em 12 horas). O perfil `agentes` é o
usuário `agentes-captacao`, que lê a chave no Keychain do Mac a cada comando e por isso não vence. Ele já lia tudo o
que a conferência lê: a identidade, a operação `estado` da função da migração e o registro do leitor. Quando alguém
pede `--perfil` com a sessão vencida, a conferência segue sozinha com o perfil `agentes`. O `tests/test_perfil_aws.py`
reprova o programa de `scripts/` que volte a ter o `ramon-admin` como padrão, e a única exceção é o
`scripts/aws/segredo_migracao.sh`. O que cada perfil faz, e o que o perfil `agentes` ainda não lê, está em
`docs/runbook.md`, na seção "Publicar e conferir a publicação".

**A chamada ao modelo de linguagem pelo perfil agentes (11/12/2026, declarada e ainda não aplicada).** O arquivo
`infra/github/agentes.tf` declara uma política gerenciada, anexada ao usuário dos agentes (ela não cabe como política em linha, que tem teto
de 2.048 caracteres por usuário). Ela lê a lista dos modelos e
dos perfis de inferência do Bedrock (o serviço da AWS que cobra o modelo de linguagem por uso) e chama só os dois
modelos nomeados na variável do arquivo, o Claude Haiku 4.5 e o Claude Sonnet 4.5, pelo perfil de inferência dos
Estados Unidos. O `tests/test_agentes_modelo.py` reprova a política que passe a chamar qualquer modelo ou que ganhe
ação de escrita na parte da lista. A política só vale depois que o administrador aplicar, com o comando único que
está em `infra/github/README.md`. Em 11/12/2026 o perfil teve negadas a lista e a chamada, e por isso os dois
identificadores ainda não foram conferidos na conta. O programa `analises/medicao_modelo_termos_2026-12-11/extrai_rotulados.py`
guarda os rótulos dados à mão no estudo dos termos e monta o conjunto de exemplos que a medição do modelo vai usar.
O passo que monta a entrada de cada contrato achado e grava a resposta no banco ainda não existe (lista 2, item 26).

**O lote do modelo de linguagem na nuvem (12/12/2026, declarado e ainda não publicado).** A passada mensal dos
contratos novos roda pelo lote do Bedrock (o trabalho em lote, que lê um arquivo com uma linha por contrato e grava
as respostas em outro), porque a chamada sob demanda tem cota 0 de tokens por dia na conta e o lote tem cota
própria e custa metade. O `carga_mapa/terraform/lote_modelo.tf` declara três peças. O lugar no S3 são duas pastas
do bucket de dados, `modelo/entrada/` para o arquivo de entrada e `modelo/saida/` para as respostas. O papel
`carga-mapa-lote-modelo-bedrock` é o que o Bedrock assume: ele só lê a entrada, grava a saída e chama o Claude
Haiku 4.5 pelo perfil de inferência dos Estados Unidos, e só o Bedrock desta conta o assume, para trabalho em lote.
A função `carga-mapa-lote-modelo`, fora da VPC e na imagem do laço, é o papel que dispara a passada: a operação
`pede` lê a entrada, confere o formato, as linhas (de 100 a 100.000, as cotas da AWS) e o custo máximo contra o
teto de US$ 2 do código, e pede o trabalho. Desde 13/12/2026 o pedido chamado à mão pode trazer um teto próprio
(`teto_deste_pedido_em_dolares`), que vale só para ele e nunca passa do limite duro de US$ 5,00 do código
(`LIMITE_DURO_EM_DOLARES`). As operações `estado` e `para` leem e interrompem o trabalho. O custo
máximo usa os preços do lote lidos na lista de preços oficial da AWS em 12/12/2026 (US$ 0,55 por milhão de tokens
de entrada e US$ 2,75 por milhão de saída) e conta 2 caracteres por token, para ficar acima do custo real. A
função entrega ao Bedrock só o papel do lote. O pedido e a parada do trabalho só valem depois que o administrador
subir o teto dos serviços (linha dos tetos acima), e a pasta só é publicada depois disso. O código é o
`carga_mapa/lote_modelo.py`, com os testes em `tests/test_lote_modelo.py`.

**A leitura diária pelo modelo da nuvem (13/12/2026, ligada no código desde o PR de 13/12/2026).** É o passo 3 do desenho da classificação (decisões
986 e 987: "Revisar tudo." e "Se os contratos são diários, a análise é diária."). Entrada: o relógio de hora em hora
do `carga_mapa/terraform/leitura_do_modelo.tf`, que chama a função `carga-mapa-leitura-do-modelo`
(`carga_mapa/leitura_do_modelo.py`), fora da VPC e na imagem do laço. O que acontece: com um trabalho em curso no
Bedrock a função só pergunta como ele está, e quando ele acaba ela lê as respostas no S3 e grava cada uma pela função
do banco, em pedidos de 200, um depois do outro (operação `classificacoes.gravar_do_modelo`). Sem trabalho em curso,
e uma vez por dia, ela pede à função do banco os pares sem resposta com a versão vigente do critério (operação
`classificacoes.sem_resposta`, uma página de 500 por vez), monta o arquivo do lote com o texto de
`contato/criterio_da_classificacao.py`, calcula o custo máximo do volume inteiro pela conta de
`carga_mapa/lote_modelo.py`, grava o custo no log e para quando ele passa do teto de US$ 2,00 desse arquivo. Abaixo
do teto e com 100 linhas ou mais, ela pede o trabalho à função do lote. Saída: as linhas da tabela
`classificacao_do_contrato_potencial` com a origem `modelo_da_nuvem` e a versão do critério. A resposta fora do
formato e a linha com erro entram como dúvida, e o par que já tem resposta com a mesma versão nunca é lido de novo
nem regravado. O par que uma pessoa respondeu com o modelo forte (origem `pessoa_com_modelo_forte`) também nunca é
lido de novo nem regravado, nem quando a versão do critério muda. A leitura nasceu desligada e o PR de 13/12/2026 trocou o padrão da variável `leitura_do_modelo_ligada` de
`carga_mapa/terraform/variables.tf` para true (modo direto, rota anthropic, Haiku 5.5, e a segunda leitura pelo Fable 5.2 no mesmo relógio). Com a variável em false o relógio fica parado e a função recusa a rodada do relógio. O teste de 100
contratos é a chamada à mão com `{"op": "roda", "teste": true}`, que roda com a leitura desligada e grava as respostas
de verdade. A chamada à mão também aceita um teto próprio só para aquela rodada, com
`{"op": "roda", "teto_desta_rodada_em_dolares": 4.5}`: o valor acima do limite duro de US$ 5,00, zero, negativo ou que
não é número é recusado antes de qualquer leitura, o log grava o custo do volume com o teto que valeu e de onde ele
veio, e a rotina agendada usa sempre o teto de US$ 2,00, porque o evento do relógio não traz o campo. Duas chamadas à
mão dentro de 300 segundos não pedem dois lotes. O modelo lê o contrato e a compra em andamento: o parâmetro é a constante `LE_A_COMPRA_EM_ANDAMENTO` de
`contato/criterio_da_classificacao.py`, e com ela a compra lida recebe em `contato/situacao.py` o tratamento do
contrato com a mesma resposta (ponto 26, item c). Os testes ficam em `tests/test_leitura_do_modelo.py` (sem nuvem e sem modelo) e em
`tests/test_classificacao_pelo_modelo.py` (Postgres de teste).

**O modo direto da leitura diária (13/12/2026, padrão desde o PR de 13/12/2026).** A função `carga-mapa-leitura-do-modelo` tem dois modos,
pela variável `leitura_do_modelo_modo` de `carga_mapa/terraform/variables.tf` (`CARGA_LEITURA_MODO` na função): `lote`,
que é o descrito acima, e `direto`, o padrão desde 13/12/2026. Entrada do modo direto: a primeira página da fila dos pares sem
resposta (até 500 pares). O que acontece: a função chama o modelo um par por chamada, sem esperar juntar 100, com o
mesmo texto do critério e o mesmo texto por par do lote, e grava as respostas pela mesma operação
`classificacoes.gravar_do_modelo`, de 25 em 25. A resposta fora do formato entra como dúvida, e o par cuja chamada
falhou fica sem resposta e volta na rodada seguinte. Saída: as mesmas linhas de `classificacao_do_contrato_potencial`
com a origem `modelo_da_nuvem`. A rota é a variável `leitura_do_modelo_rota` (`carga_mapa/rota_do_modelo.py`):
`amazon`, o padrão, chama o InvokeModel do Bedrock com o Claude Haiku 4.5 (US$ 1,10 por milhão de tokens de entrada e
US$ 5,50 de saída), e `anthropic` chama a Messages API da Anthropic com o Claude Haiku 5.5 (US$ 0,10 e US$ 0,50), com
a chave lida do parâmetro cifrado `/contato/venda/anthropic_leitura_do_modelo` do Parameter Store (variável
`leitura_do_modelo_parametro_da_chave`). O valor da chave nunca entra em arquivo, log, erro ou retorno. O teto em
dólares é o do código (`TETO_EM_DOLARES`, US$ 2,00, ou o teto próprio da chamada à mão): cada chamada soma o custo
máximo dela com o preço da rota, e na rodada do relógio a soma vale para o dia inteiro (campo `direto_no_dia` do
estado no S3). O ritmo vem de `leitura_do_modelo_pausa_em_segundos` (0,5) e de
`leitura_do_modelo_chamadas_por_minuto` (30), e a rodada para de chamar quando faltam menos de 45 segundos para a
função acabar. Três falhas seguidas do modelo, ou um erro que repetir não resolve, param a rodada com erro e ligam o
alarme. O teste e a chamada com teto próprio podem trocar o modo e a rota só para aquela chamada
(`{"op": "roda", "teste": true, "modo": "direto", "rota": "anthropic"}`). Os testes ficam em
`tests/test_leitura_direta.py`, com o cliente do modelo simulado.

O papel da função tem, desde o PR do conserto do cartão 1 (13/12/2026, ainda sem publicar), a permissão da rota
`anthropic`: ler o parâmetro da chave, e só ele. A da rota `amazon` continua fora, e o modo direto por ela falha com
erro de permissão até entrar. As regras ficam em `data.aws_iam_policy_document.leitura_do_modelo`
(`carga_mapa/terraform/leitura_do_modelo.tf`) por decisão do Ramon, e as duas cabem no teto dos serviços
(`infra/github/tetos/servicos.json.tftpl`), que já lista as ações. Para a rota `amazon`: a ação InvokeModel do
Bedrock em `local.arn_perfil_do_lote` e em `local.arn_modelo_do_lote`. Para a rota `anthropic`: a ação GetParameter
do SSM no parâmetro da chave. A rota `amazon` ainda depende de a AWS subir as cotas de chamada direta do Haiku 4.5,
que estão em 0 na conta, e a rota `anthropic` depende de a chave existir no parâmetro.

O que o PR do conserto do cartão 1 mudou nessa função em 13/12/2026, ainda sem publicar:

- As paradas que não leem nada viram erro da função, para o alarme avisar: a rodada do relógio que para no teto do
  lote, os pares que esperam mais de 3 dias para juntar o mínimo do lote, o trabalho que passa de 36 horas e o trabalho
  que morre. O alarme da função olha 1 hora em vez de 24.
- O pedido de cada par diz ao modelo que o texto do contrato é dado e não ordem, e fecha esse texto entre `<contrato>`
  e `</contrato>`. O texto do critério e a versão dele são os mesmos, então nenhum par volta para a fila.
- O ensaio (`{"op": "ensaio", "rota": "anthropic", "modo": "direto", "pares": 100}`) relê até 100 pares que já têm
  resposta, pela rota do evento, não grava nada na tabela da classificação e devolve a comparação com a resposta do
  banco, os tokens e o custo, dentro do teto em dólares que já existia. Ele só existe no modo direto. A amostra vem da
  operação de leitura `classificacoes.com_resposta`. Testes em `tests/test_ensaio_da_leitura.py`.
- A segunda leitura (`{"op": "segunda_leitura"}`) lê com o Claude Fable 5.2 (`claude-fable-5-2`, US$ 8 e US$ 40 por
  milhão de tokens de entrada e de saída, no modo direto pela rota `anthropic`) cada par que ficou em dúvida, uma vez
  por versão do critério. Até 14/12/2026 a rodada do relógio fazia essa leitura direta depois da leitura
  diária, e hoje a do relógio vai pelo lote da Anthropic (o item seguinte), com o mesmo teto de US$ 2,00 por dia.
  A chamada à mão continua direta, com o custo máximo somado antes de cada chamada. A chamada à mão aceita um teto próprio para o dia de até US$ 45,00.
  Desde 14/12/2026 são dois gastos do dia no arquivo de estado `segunda_leitura.json`: a chamada sem teto próprio (a
  do relógio) soma em `relogio_no_dia`, e a chamada com teto próprio soma em `direto_no_dia`. A passada à mão não
  gasta os US$ 2,00 do relógio, e o gasto máximo de um dia é US$ 2,00 do relógio mais o teto próprio da passada à mão.
  O campo que ainda não existe no estado vale zero.
  O que o modelo forte decide entra no banco com o nome dele e a origem `modelo_forte`, e o que ele também devolve como
  dúvida continua dúvida e é o que chega à pessoa. As operações são `classificacoes.duvidas_para_o_modelo_forte` e
  `classificacoes.gravar_do_modelo_forte`, e o ensaio com `"leitura": "segunda"` relê as dúvidas sem gravar e conta
  quantas o modelo forte resolveria. Ela anda no relógio da leitura diária, que o PR de 13/12/2026 liga
  (`leitura_do_modelo_ligada = true`). Testes em `tests/test_segunda_leitura.py`.
- A segunda leitura do relógio vai pelo lote da Anthropic, com a parte fixa da pergunta em cache
  (`carga_mapa/segunda_em_lote.py`, PR de 14/12/2026, ainda sem publicar e sem rodar na nuvem). Palavras do Ramon,
  14/12/2026: "fable em lote com cache, pode escrever". Na rodada do relógio a função deixou de chamar o Claude
  Fable 5.2 uma dúvida por chamada. Ela lê a mesma fila, monta o mesmo pedido com o critério num bloco de sistema
  com cache, reserva o custo máximo no mesmo contador `relogio_no_dia` (teto de US$ 2,00 por dia) e cria um lote
  (`POST /v1/messages/batches`). Uma rodada seguinte pergunta pelo lote e, quando ele acabou, grava as respostas
  pela mesma `classificacoes.gravar_do_modelo_forte`. É um lote por vez, e por isso cada dúvida vai uma vez só ao
  modelo forte. O pedido expirado ou com erro deixa a dúvida na fila, o envio sem resposta é procurado na lista
  dos lotes antes de qualquer envio novo, e o lote que não se deixa colher em 30 horas é deixado, com erro para o
  alarme da função. O resumo da rodada traz `lotes_enviados`, `lotes_colhidos`, `lotes_pendentes` e
  `lotes_abandonados`. O estado do lote fica em `modelo/entrada/leitura-diaria/segunda_leitura_em_lote.json`. A
  chamada à mão (`{"op": "segunda_leitura"}`) não lê o par que está num lote pendente. O lote só sai com pelo
  menos 5 dúvidas na fila (`LOTE_MINIMO`), o menor número em que o custo esperado de cada dúvida cabe nos 5
  centavos de real do Ramon (14/12/2026: "Cinco, pode segurar a dúvida para se juntar às outras."): US$ 0,009051
  (4,89 centavos) com 5 e US$ 0,009460 (5,11 centavos) com 4, a R$ 5,40 por dólar. Com menos de 5 as dúvidas ficam
  na fila, sem prazo, e o resumo diz `duvidas_esperando_juntar`. O evento à mão `{"op": "prova_do_lote"}` (PR de
  14/12/2026) envia pelo mesmo caminho 5 dúvidas que o modelo forte já leu, para conferir na nuvem um envio e uma
  colheita com a fila vazia: a colheita do lote de prova não chama a função do banco, o resultado fica em
  `modelo/entrada/leitura-diaria/prova_do_lote/` no bucket e os resumos dizem `"prova": true`. Com os tokens medidos no
  ensaio de 14/12/2026 e o preço do Fable no lote, a dúvida sai a US$ 0,0058 (US$ 0,0075 com a saída de 297
  tokens que o Fable gastou na chamada direta), e na chamada direta ela custava US$ 0,0278. Testes em
  `tests/test_segunda_em_lote.py`.
- O ensaio em lote (`carga_mapa/ensaio_em_lote.py`, publicado e rodado em 14/12/2026) mede quanto
  custa uma dúvida relida pelo Claude Opus 5.5 (`claude-opus-5-5`) no lote da Anthropic, com o critério em cache.
  O evento `{"op": "ensaio_em_lote", "pedido": "enviar"}` pega até 100 pares que o Claude Fable 5.2 já leu (a
  operação de leitura `classificacoes.lidas_pelo_modelo_forte`, na proporção real entre os resolvidos e os que
  continuam em dúvida, sempre os mesmos pares), soma o custo máximo e, abaixo do teto de US$ 1,50 por dia, cria o
  lote. O evento `{"op": "ensaio_em_lote", "pedido": "colher"}` pergunta pelo lote e, quando ele acaba, grava no
  bucket o arquivo `modelo/entrada/leitura-diaria/ensaio_em_lote/resultado_<id do lote>.json`, com o custo medido por
  dúvida, quantas o Opus resolveu, em quantas ele deu a mesma classificação do Fable e as discordâncias com o id.
  Ele não grava nada no banco e não toca no estado da leitura de todo dia. O `max_tokens` do ensaio é 768 (a leitura
  de todo dia usa 1.024) e o cache é o de 5 minutos, para o pior caso de 100 pares caber no teto. Testes em
  `tests/test_ensaio_em_lote.py`. Na primeira publicação o arquivo ficou fora da imagem da função, e o pedido de
  enviar caiu no import, sem criar lote. A linha COPY do alvo `laco` do `carga_mapa/Dockerfile` passou a levar o
  arquivo, e `tests/test_imagem_do_laco.py` reprova todo módulo de `carga_mapa` que uma função importa e que a
  imagem não leva.

A chave `grava_publicacao` está ligada desde 08/12/2026. O workflow nunca passa o valor dela, então ligar ou desligar
a chave é uma PR que muda o padrão em `carga_mapa/terraform/variables.tf`.

### 1.8 A visita diária ao site do Tribunal de Contas de Minas, pelo Mac

O portal de dados abertos do Tribunal de Contas de Minas põe um teste de robô na entrada (o quadro "AUTENTICANDO"), e
por isso o download sai do Safari do Ramon, no Mac, numa janela de trabalho minimizada, por um programa sem modelo de
linguagem. Cada arquivo é um pacote de um ano do estado inteiro, com um arquivo por cidade (853). Palavras do Ramon em
16/12/2026: "download diário. Contrato que entrou num dia tem que aparecer no outro, no máximo."

| Peça | O que faz | Onde fica |
|---|---|---|
| O programa de download | Abre uma aba do portal na janela de trabalho, espera o quadro sumir sozinho por até 60 segundos e olha o pacote de cada ano, do corrente até 2022. A página não mostra a data do pacote. Ela mostra a quantidade de arquivos e o tamanho, e o endereço do botão Baixar termina no número do pacote. Com os três iguais aos da última vez, nada é baixado. O ano que mudou é baixado, os contratos e a lista de órgãos dele. O programa confere o tamanho contra o que a página informou, o fim do arquivo, a contagem de arquivos e o ano, e grava tudo em `~/sistemas/venda/tce_mg/dt=<dia>/`, com um `manifesto.json`, que lista cada arquivo com o tamanho e o hash. O pacote gerado de novo com o mesmo conteúdo não vai para a nuvem. No fim da mesma rodada ele manda a pasta e a data da visita, pelo envio da lista 1.10. A pasta fica fora do git. | `contato/jobs/tce_download.py` |
| As paradas | Quando o quadro não some em 60 segundos, ou volta no meio da rodada, o programa para com a aba parada, sem clicar, sem recarregar e sem tentar de novo no dia. Recusa do site (403, 429 ou "Request Rejected") trava as rodadas seguintes até alguém rodar o programa com `--libera`. Ele espera 5 segundos entre um pedido e outro e entra no portal uma vez por dia. | `contato/jobs/tce_download.py` |
| O ritmo | Uma visita por dia. Os outros horários do dia só entram quando a visita ainda não aconteceu, e só continuam a rodada que o limite de tempo cortou, do arquivo em que ela parou. O estado fica em `~/sistemas/venda/tce_mg/estado.json`, com duas datas que são coisas diferentes: `ultima_visita`, o dia em que o Mac olhou todos os anos, e `gerado_no_tribunal_em`, a data que cada pacote traz dentro. | `contato/jobs/tce_download.py` |
| O aviso | A parada da visita, o envio que falhou, ou 2 dias sem uma visita completa (prazo decidido pelo Ramon em 17/12/2026, "aviso: concordo com o prazo.", entrada 1056 do registro de decisões), vira até 3 linhas em `~/.claude/avisos/ativos.json`. O lembrete de turno do Claude Code no Mac (fora deste repositório) lê esse arquivo e mostra as linhas só no chat do Escritório. O pacote velho com a visita em dia não vira aviso, porque é o ritmo do tribunal. O e-mail da visita atrasada sai da nuvem (lista 1.10). | `contato/jobs/tce_download.py` |
| A conferência da carga e o aviso de falha | Desde 17/12/2026, para qualquer fonte fechada. Palavras do Ramon, 17/12/2026: "O aviso é só se falhar, não que precise de conferência." Quando a visita baixa um pacote que mudou, nasce uma pendência em `~/.claude/avisos/conferencia_ativos.json` (o lembrete do chat não lê), sem linha no chat. Em cada rodada seguinte o Mac lê o `bruto/<fonte>/carga.json` que a carga da nuvem grava (lista 1.10), com o perfil `agentes`, que já lê e grava essa pasta. Carga gravada: a pendência sai em silêncio. Carga falhou, ou não rodou depois da noite do envio: nasce a entrada `<fonte>_arquivo_novo` em `~/.claude/avisos/ativos.json`, com uma linha que diz o que falhou e o dia, e que só sai com `python -m contato.aviso_do_arquivo_novo --fonte <fonte> --fecha`. A rotina parada (2 dias no chat, 3 por e-mail) é outro aviso e não mudou. Nenhuma permissão nova. | `contato/aviso_do_arquivo_novo.py` e `contato/jobs/tce_download.py` |
| A prova do aviso da visita atrasada | Atrasa a última visita completa em 3 dias no estado do Mac, grava o aviso, confere pelo próprio lembrete do chat que a linha "há 3 dias" aparece, e devolve o estado e os avisos byte a byte. Recusa começar com a tarefa do launchd carregada ou com outra prova ligada. Com `--liga` o aviso fica até `--desliga`, para a conferência no chat de verdade. | `python -m contato.prova_do_aviso_de_atraso --instancia venda [--liga \| --desliga]`, em `contato/prova_do_aviso_de_atraso.py` |
| A agenda, ligada em 17/12/2026 | A tarefa do launchd que chama o programa todo dia às 10:00, 13:00, 16:00 e 19:00 foi instalada no Mac em 17/12/2026. São quatro horas porque a rodada se perde quando o Mac está desligado na hora, e a seguinte tenta de novo. O portal continua com uma entrada por dia. A prova do envio na nuvem veio antes (item 22 da lista 2). | `launchd/com.bringdata.venda-tce-download.plist` |
| Os testes | 34 testes rodam o programa contra um portal e um S3 de mentira: o quadro que não some, o quadro que some sozinho, o quadro que volta no meio, a recusa, o dia sem pacote novo, o ano que mudou sozinho, o pacote gerado de novo com o mesmo conteúdo, o ano novo que ainda não saiu, o arquivo cortado, o pacote que sumiu da tela, o aviso de até 3 linhas, o envio que falha, fica pendente e sobe na rodada seguinte sem entrar no portal, e o aviso do arquivo novo do pacote que mudou até o resultado da carga e o comando que fecha. Outros 10 testes, em `tests/test_aviso_do_arquivo_novo.py`, cobrem cada estado do aviso, a linha que cabe no lembrete ao lado do atraso, e a prova do aviso com um lembrete de mentira e, no Mac do Ramon, com o de verdade. | `tests/test_tce_download.py` e `tests/test_aviso_do_arquivo_novo.py` |

Em 11/12/2026 o programa rodou uma vez de verdade, com uma entrada só no portal: o quadro sumiu sozinho em 2,4 segundos,
sem clique nenhum, e os arquivos ficaram em `~/sistemas/venda/tce_mg/dt=2026-12-11/`. A visita diária ainda não rodou
no portal de verdade (item 22 da lista 2).

### 1.9 Os contratos do Tribunal de Contas de Minas na nuvem

Desde 12/12/2026 o arquivo baixado pela lista 1.8 tem para onde ir: a tabela `contrato_do_tribunal_de_contas_de_minas`
e o programa que a enche. O Ramon decidiu em 10/12/2026 "Se for preciso, a gente constrói leitor na nuvem, independente
de como.", e em 12/12/2026 "11.47- 29 em 100 é um ganho que justifica. Vamos seguir." (na amostra de 11/12/2026, 29 dos
100 contratos do Tribunal não estavam no Portal).

| Peça | O que faz | Onde fica |
|---|---|---|
| A tabela dos contratos do Tribunal | Uma linha por contrato declarado ao Tribunal, de qualquer assunto, com a chave do SICOM, a cidade, o órgão (nome, tipo e o CNPJ achado na tabela `orgao`), o objeto, as datas, os valores, o fornecedor quando é empresa, os aditivos, a rescisão e as quatro colunas da comparação com o Portal. Nenhum dado de pessoa entra. A ficha, coluna por coluna, está em `docs/banco_de_dados.md`. | `contato/migrations/0019_contrato_do_tribunal_de_contas_de_minas.sql`, com o caminho de volta em `contato/migrations/volta/0019_contrato_do_tribunal_de_contas_de_minas.sql` |
| O leitor dos arquivos | Lê o `manifesto.json` e os pacotes de um download, da pasta do Mac ou do S3 (o mesmo código: do S3 o pacote é copiado pelo `aws s3 cp` no Mac, ou pelo boto3 no contêiner da carga na nuvem), abre o zip de cada cidade e monta a linha de cada contrato a partir dos CSVs `contratos`, `termoContrato`, `resContrato` e `contContrato`, e do `orgao.csv` do pacote de órgãos. O CSV é lido sem tratar aspas, porque a leitura com aspas emendava linhas (35 das 24.830 linhas de 2026 da amostra sumiam). O signatário, o representante e o `orgaoResp.csv` nunca são lidos. | `contato/tce_mg.py`, nas funções `ler_orgaos`, `ler_contratos` e `montar_contratos` |
| A carga | Manda as linhas em lotes de 200 à operação `contratos_do_tribunal.gravar` da função do banco, cada lote numa transação dentro dos 15 segundos da função, e no fim de cada cidade manda a cidade fechada, que vira a linha dela em `progresso_da_leitura_por_data_e_fonte` (fonte `tce_mg`, lista `contrato/<ano>`, pedaço = IBGE, com o total do CSV e o total gravado). Carregar o mesmo arquivo de novo atualiza as linhas e não repete nenhuma. O CNPJ do órgão é preenchido no banco pela tabela `orgao` (cidade e tipo), para a prefeitura e a Câmara. Com `--banco <url>` ela grava direto num banco, pelo mesmo código da função, sem a nuvem. | `python -m contato.tce_mg carregar <pasta ou s3://...>`, com as operações em `contato/lambdas/banco.py` e a permissão de escrita em `carga_mapa/permissoes.py` |
| A comparação entre fontes | Desde 15/12/2026 a comparação é uma peça só, para qualquer par de fontes, fora do leitor do tribunal. A lista dos pares mora em `PARES` (hoje um par: `tce_mg` procurado em `pncp`), e nenhum comando da peça traz nome de fonte. A operação `contratos.comparar_entre_fontes` da função do banco lê uma fatia de até 500 contratos (200 por padrão) e procura, na `publicacao` da outra fonte, o contrato do mesmo CNPJ de órgão e do mesmo fornecedor (a matriz e a filial valem como o mesmo) assinado com até 31 dias de diferença, pelo valor (até 1%, régua `mesmo_valor`) ou pelo objeto (5 palavras em comum e 80% do texto mais curto, régua `mesmo_objeto`). Quando um dos lados veio sem fornecedor, o valor e o objeto têm de bater juntos. Na frente da fila vem o contrato suspeito de produto nosso (o que a busca por palavras gravou em `contrato_potencial`) que ainda não tem resultado. O resto dos contratos da fonte só entra com `so_suspeitos` falso, a partir da posição `depois_de`. A busca dos candidatos é por contrato (o CNPJ dele e a janela dele), em blocos de 50. O contrato que chegou sem o CNPJ do órgão é procurado na mesma cidade e no mesmo fornecedor, pelo índice da migração 0026, e só é ligado quando o nome do órgão concorda: pelo valor até 1%, ou pelo objeto com 80% das palavras, até 3 dias e um contrato só do fornecedor naquele órgão. `--refazer-resultado` passa de novo só pelos contratos que saíram com o resultado pedido: `tem` refaz as ligações, e a que a régua recusa sai ou é trocada, e `orgao_sem_cnpj` refaz os que saíram sem busca. O resultado de cada contrato (`tem` com a chave da cópia, `nao_tem`, ou `orgao_sem_cnpj`, quando o contrato também veio sem a cidade, o fornecedor ou a data) fica só na tabela `comparacao_do_contrato_com_outra_fonte`. A resposta traz `suspeitos_por_comparar`. A operação antiga `contratos_do_tribunal.comparar_com_o_portal` saiu. Em 15/12/2026 nada disso foi publicado na nuvem. | `contato/comparacao_entre_fontes.py`, nas funções `comparar`, `casar`, `mesmo_fornecedor`, `casar_sem_cnpj` e `janelas`, `contato/migrations/0026_indice_dos_contratos_por_cidade_e_fornecedor.sql`, a operação em `contato/lambdas/banco.py`, `python -m contato.tce_mg comparar` (com `--com-o-resto` para o resto do arquivo e `--refazer-resultado` para os que já saíram com um resultado) e `tests/test_comparacao_entre_fontes.py` |
| O relógio da comparação | O EventBridge Scheduler chama a função do banco aos 14, 29, 44 e 59 minutos de cada hora, menos na hora das 06:00, com a operação `contratos.comparar_entre_fontes` e limite 200, sem par e sem posição, pelo papel `carga-mapa-relogio`, que tem a permissão de chamar a função do banco. Sem par, a chamada passa por todos os pares de `PARES` e compara os suspeitos de produto nosso que estão sem resultado. No lugar que sobra na fatia, ela procura de novo os suspeitos que saíram como `nao_tem` há mais de um dia, porque a cópia pode chegar à outra fonte depois da comparação. O resto da fonte não entra. O relógio está LIGADO desde 15/12/2026 (a variável `comparacao_tce_mg_ligada` vale true, por ordem do Ramon: "ligar"), porque o suspeito passou a esperar a comparação antes de ir ao modelo. De 13 a 15/12/2026 ele ficou desligado ("6- sim, pode desligar."), depois de a rodada de 12 e 13/12/2026 comparar o arquivo inteiro do tribunal (196.234 de 247.002 comparados com CNPJ não estavam no Portal). As contagens de cada chamada saem numa linha do log da função do banco. O recurso e as variáveis guardam o nome antigo, para o Terraform não apagar e recriar o relógio. Nenhum modelo de linguagem é chamado. | `carga_mapa/terraform/tce_mg.tf`, com a permissão no `aws_iam_role_policy.relogio` de `carga_mapa/terraform/laco.tf` e as variáveis em `carga_mapa/terraform/variables.tf` |
| A agenda diária da carga | Desde 16/12/2026 a carga da nuvem não é mais só do tribunal. O job e o fluxo das 21:00 valem para qualquer fonte fechada e estão na lista 1.10. O job chama este leitor pelas funções `ja_carregado` e `carregar`, com o destino `DestinoBanco`, que grava direto no banco com o usuário restrito. Com `so_o_que_mudou`, o `carregar` compara cada contrato e cada termo do arquivo com o que já está no banco e grava só o novo e o diferente (`contratos_que_mudaram`, aqui, e `que_mudaram`, em `contato/termo_do_contrato.py`). A cidade que já entrou com a data da pasta, ou com uma mais nova, nem é comparada. Na noite em que nenhuma pasta precisa de carga, o job roda só o passo do contrato que só veio em aditivo (`gravar_aditivos_sem_contrato`, linha abaixo) com a pasta mais nova. | `contato/tce_mg.py` e `contato/jobs/carga_fonte_fechada.py` |
| Os tetos da comparação | Desde o incidente de 12/12/2026 (das 14:47 às 15:01 as chamadas passaram dos 15 s da função e as leituras cortadas continuaram no banco), cada comando da comparação tem statement_timeout de 10 s, ou menos quando a chamada já gastou tempo. A chamada inteira tem prazo de 13 s, não começa busca nova depois de 6 s, e o contrato que não coube fica para a chamada seguinte (`ficaram_para_a_proxima`). A transação que grava encerra em 3 s a sessão parada (idle_in_transaction_session_timeout), e o índice parcial `idx_publicacao_contrato_do_portal_por_orgao_e_assinatura` (CNPJ e assinatura, só contrato do Portal) aplica a janela de datas dentro do índice. A linha de comando `comparar` anda uma fatia de 200 por vez, com 2 s entre elas, não chama a função nos 3 minutos de cada rodada da coleta e para na fatia acima de 8 s, no primeiro erro, ou na fatia que não comparou nenhum contrato, sem nova tentativa. | `contato/comparacao_entre_fontes.py`, `contato/tce_mg.py` e `contato/migrations/0020_indice_dos_contratos_do_portal_por_orgao.sql` |
| O contrato do tribunal na tabela comum | Desde 15/12/2026 a gravação (`contratos_do_tribunal.gravar`) leva cada contrato, na mesma transação, para a tabela `publicacao`, com a fonte `tce_mg` na linha, e a tabela do arquivo continua recebendo a linha inteira. Palavras do Ramon, 12/12/2026: "Se é contrato, tem que ficar na mesma tabela dos outros contratos, diferenciando por fonte." A operação `contratos_do_tribunal.levar_para_a_tabela_comum` (`python -m contato.tce_mg levar`) leva, em fatias de até 500, os contratos que já estavam na tabela do arquivo, sem reler arquivo. O comando retoma da posição dada em `--depois-de`, espera e segue na fatia lenta ou na chamada que falha por tempo (até `--tentativas` seguidas), e quando para imprime a posição e o comando inteiro de retomada, com o dia e a hora em cada linha do registro. O resultado da comparação com o Portal vai junto para a tabela `comparacao_do_contrato_com_outra_fonte` (migração 0023), que liga a linha do tribunal à linha do Portal do mesmo contrato, e as duas linhas ficam. Desde a entrega seguinte, do mesmo dia, o contrato levado passa pela marca de produto de toda publicação (`marcar_as_gravadas`, em `contato/marca.py`, sem lista de fontes): o que casa com um termo do catálogo entra na fila da leitura pelo modelo e na situação do órgão. A lista dos órgãos sem publicação olha só a fonte do período lido. A operação `contratos.contar_por_fonte` (`python -m contato.tce_mg contar`) conta a `publicacao` por fonte. Em 15/12/2026 nada disso foi publicado, migrado ou carregado na nuvem. | `contato/tce_mg.py`, `contato/contrato_entre_fontes.py`, `contato/marca.py`, `contato/orgao_sem_publicacao.py`, `contato/migrations/0023_comparacao_do_contrato_com_outra_fonte.sql`, com o caminho de volta em `contato/migrations/volta/0023_comparacao_do_contrato_com_outra_fonte.sql`, e `tests/test_tce_mg.py` |
| O aditivo e a rescisão de qualquer fonte, e a ligação ao contrato | Desde 15/12/2026 o aditivo e a rescisão de contrato de qualquer fonte moram na tabela `termo_do_contrato` (migração 0024), com a fonte na linha. Palavras do Ramon, 15/12/2026: "O aditivo de qualquer fonte mora num lugar só, também com a fonte na linha." O leitor de tribunal (`contato/tce_mg.py`) entrega os termos de cada cidade antes dos contratos dela, pela operação `termos_do_contrato.gravar`, e a peça única da ligação (`contato/termo_do_contrato.py`, `ligar`) refaz na `publicacao` o fim pelos aditivos (a maior data, sem teto), a contagem de aditivos, se foi rescindido e a data da rescisão (`rescindido_em`), com os termos de todos os anos. O termo sem contrato fica guardado e é ligado quando o contrato chega. A prova é `python -m contato.tce_mg termos`. A situação do órgão ainda não lê a data da rescisão nem o contrato de fonte sem marca de produto. | `contato/termo_do_contrato.py`, `contato/tce_mg.py`, `contato/lambdas/banco.py`, `contato/migrations/0024_termo_do_contrato.sql`, com o caminho de volta em `contato/migrations/volta/0024_termo_do_contrato.sql`, `tests/test_termo_do_contrato.py` e `tests/test_tce_mg.py` |
| O contrato que só veio em aditivo conta como contrato ativo | Desde 16/12/2026. Palavras do Ramon, 16/12/2026: "Então precisa contar. Precisamos ter aditivos contando como contratos ativos." O leitor de tribunal abre os pacotes de todos os anos e separa os aditivos cujo contrato não está em nenhum deles (`ler_aditivos_sem_contrato`). O aditivo que cita uma chave e é de um contrato que está no arquivo com outra chave (mesmo órgão, número, ano e dia da assinatura, e um candidato só) é ligado a esse contrato. O resto vai à operação 48 da função do banco (`termos_do_contrato.gravar_contratos_sem_o_original`), que serve qualquer fonte: quem decide são os termos dele já gravados, a maior data nova de fim tem de ser de hoje em diante, e a rescisão encerra. O que conta vira uma linha da `publicacao`, uma por contrato, com a fonte na linha e `aditivo sem o contrato original` na coluna `tipo`. O texto dos aditivos e dos itens vai no objeto e passa pela mesma busca por palavras e pela mesma fila do modelo barato, e sem texto o órgão continua na lista alvo com todos os produtos. O original que chega com a mesma chave troca a linha. Quando ele chega com outra chave, os aditivos passam para ele e a linha do aditivo é encerrada (`cancelada` = 1), sem ser apagada, e a situação do órgão deixa a linha encerrada fora da conta. A carga faz o passo no fim, e o comando leve roda só ele. Na comparação com o Portal o aditivo de Minas não liga ao contrato de lá, porque não traz o fornecedor nem o valor. No arquivo de 11/12/2026 lido em 16/12/2026, num banco do Mac, foram 2.074 contratos gravados, e 1.099 deles com texto. | `contato/tce_mg.py`, `contato/termo_do_contrato.py`, `contato/situacao.py` e `python -m contato.tce_mg aditivos-sem-contrato <pasta ou s3://...> --perfil agentes` |
| As colunas que só uma fonte publica | Desde 15/12/2026 (migração 0025) a `publicacao` tem seis colunas para o que só uma fonte traz sobre o contrato, com nome que serve a qualquer fonte: `ano_do_exercicio`, `chave_do_orgao_na_fonte`, `natureza_do_objeto`, `veiculo_de_publicacao`, `valor_empenhado` e `valor_pago`. Palavras do Ramon, 15/12/2026: "5.4- Ganham lugar." O leitor de tribunal (`contato/tce_mg.py`, `_PARA_A_TABELA_COMUM`) leva as seis do arquivo para a linha do contrato, na gravação e no `levar`, e a tabela do arquivo continua inteira. O contrato que já estava na tabela comum só ganha os valores quando o `levar` rodar de novo. Nenhum programa lê essas colunas ainda: o primeiro leitor é quem pedir a ficha do contrato ou filtrar por natureza do objeto. |
| Os testes | Rodam sobre um recorte real do download de 11/12/2026 (Natércia, 6 linhas, sem dado de pessoa): a leitura sem aspas, a linha repetida, o fornecedor pessoa física que fica de fora, a carga sem repetição com o progresso por cidade, as duas réguas da comparação e a linha de comando. Os do relógio e da agenda rodam o job duas vezes com um balde de mentira (a segunda sem gravar nada), deixam de fora a pasta sem manifesto e conferem o teto das consultas e a fila sem cursor. | `tests/test_tce_mg.py`, `tests/test_carga_fonte_fechada.py` e `tests/fixtures/tce_mg/dt=2026-12-11/` |

A primeira carga do arquivo está na base desde 12/12/2026. O que falta da rotina diária está nos itens 22, 23 e 25 da
lista 2.

### 1.10 A fonte fechada: o envio, a carga, o aviso e a prova

Fonte fechada é a que só abre pelo navegador. Um programa no Mac entra no site todo dia e baixa o que mudou, e desde
16/12/2026 o resto do caminho é o mesmo para qualquer uma: o envio à nuvem, o lugar no S3, a carga de toda noite, o
aviso da visita atrasada e a prova. A primeira fonte é o Tribunal de Contas de Minas (listas 1.8 e 1.9). A tarefa do Mac
e o fluxo da nuvem foram ligados em 17/12/2026 (item 22 da lista 2). Os comandos estão em `docs/runbook.md`,
na seção "A fonte fechada".

| Peça | O que faz | Onde fica |
|---|---|---|
| O registro das fontes fechadas | `FONTES` diz o nome, a descrição e o leitor de cada fonte. No mesmo arquivo moram as três regras que o envio, a carga e o aviso usam: o manifesto completo (cada arquivo com nome, tamanho e hash), os downloads completos no S3, do mais novo para o mais antigo, e a visita atrasada (o Mac há dias demais sem entrar no site, com o prazo do chat e o do e-mail em duas constantes). Uma fonte nova entra com a linha dela no registro, o programa de download, o leitor e o nome na permissão do envio. | `contato/fonte_fechada.py` |
| O envio do Mac | Manda a pasta `dt=<dia>` para `bruto/<fonte>/dt=<dia>/` no S3, o mesmo formato de endereço das fontes abertas. Confere cada arquivo no disco contra o manifesto, pula o que já está no S3 com o mesmo tamanho e o mesmo hash, manda o resto com o hash no pedido (o S3 recusa o que chega diferente), lê de volta o que ficou guardado e manda o `manifesto.json` por último. Depois das pastas ele manda o `bruto/<fonte>/visita.json`, com a data da última visita ao site, que sobe também no dia sem arquivo novo. O programa de download chama o envio no fim da rodada, e ele também roda à mão. | `python -m contato.envio_de_fonte_fechada --fonte <fonte> --pasta <pasta>`, em `contato/envio_de_fonte_fechada.py` |
| A permissão do envio | O Mac usa o perfil `agentes`, que ele já tem, e nenhuma chave nova entrou. A política `agentes-envio-de-fonte-fechada` deixa listar, gravar e reler só a pasta das fontes da variável `fontes_fechadas`, e não deixa apagar. | `infra/github/agentes.tf` |
| A carga da nuvem, desligada | Todo dia, às 21:00 de Brasília, o fluxo `carga-mapa-fontes-fechadas` do Airflow sem servidor sobe o contêiner das fontes abertas com o job `carga_fonte_fechada`. A última rodada do Mac começa às 19:00 e tem limite de 90 minutos, e por isso o arquivo do dia entra na mesma noite. Para cada fonte, o job acha os downloads completos no S3, pula os que já entraram inteiros e grava direto no banco só o contrato novo ou diferente, com o usuário restrito, pelo leitor da fonte. A pasta incompleta nunca é lida, e o motivo sai no resumo. Duas rodadas ao mesmo tempo não gravam em dobro, porque cada uma pede ao banco a trava da fonte e a segunda sai com `outra_rodada`. A rodada que para no meio é continuada pela seguinte, da cidade que falta. A fonte que falha não para a seguinte. O teto é de 3 horas, e o contêiner que sai com erro vira e-mail pela regra `tarefa_parou_com_erro`. Na noite sem pasta nova roda só o passo do contrato que só veio em aditivo (lista 1.9), e repetir não deixa nada em dobro. O fluxo só nasce com a variável `fluxo_fontes_fechadas_ligado` em `true`. A permissão de criar fluxo já está no papel da publicação: em 15/12/2026 a publicação do commit 4fa52f7 comparou a conta com o `infra/github` e não achou diferença. | `contato/jobs/carga_fonte_fechada.py`, `carga_mapa/fluxos/carga_tce_mg.yaml.tftpl` (o nome do arquivo é de quando só existia uma fonte), `carga_mapa/terraform/fontes.tf` e `carga_mapa/terraform/variables.tf` |
| O resultado da carga para o Mac | No fim de cada rodada o job grava `bruto/<fonte>/carga.json`, com a hora, o resultado da noite e, para cada pasta das últimas 30, se a carga dela foi gravada (com os contratos novos e mudados) ou falhou (com o erro). O Mac lê esse arquivo com o perfil `agentes` para o aviso do arquivo novo (lista 1.8). O papel da tarefa já gravava em `bruto/*`, e nenhuma permissão entrou. O arquivo que não sobe não derruba a carga, e o aviso do Mac mostra `carga_nao_rodou`. | `contato/jobs/carga_fonte_fechada.py` e `contato/fonte_fechada.py` |
| O aviso da visita atrasada | Quando a última visita que chegou à nuvem tem 3 dias ou mais (prazo decidido pelo Ramon em 17/12/2026, "aviso: concordo com o prazo.", entrada 1056 do registro de decisões), o job publica o evento `arquivo.atrasado` no barramento `carga-mapa`, e a regra `arquivo_atrasado` manda um e-mail pelo tópico `carga-mapa-alerta`, com a fonte, a última visita, o último arquivo e o motivo. A visita avisada fica em `identidade_do_banco_e_ponto_de_parada_de_cada_fonte`, na chave `<fonte>.aviso_de_atraso`, e por isso cada atraso manda um e-mail só. O atraso não é erro do job, e por isso o contêiner não manda um segundo e-mail. No chat, quem avisa é a linha da lista 1.8. Desde 17/12/2026 a mesma regra manda dois outros casos, um e-mail por pasta e por caso (a chave `<fonte>.aviso_da_carga`): a carga da pasta nova que falhou, e a pasta que estava inteira no S3 antes das 21:00 de uma noite e só entrou numa noite depois. A hora da chegada é a do `manifesto.json` no S3. Quando a nuvem não roda nenhuma noite, nenhum e-mail sai dela, e quem avisa é o `carga_nao_rodou` no chat. | `contato/jobs/carga_fonte_fechada.py`, `carga_mapa/evento.py` e `carga_mapa/terraform/alerta.tf` |
| A prova | Segue um contrato do arquivo do Mac até a lista alvo, em cinco elos, sem gravar nada: o arquivo no S3 com o tamanho e o hash do Mac, a rodada da nuvem que terminou aquela data no histórico de execução, o contrato na `publicacao` igual ao do arquivo, o contrato explicando a situação do órgão, e o órgão na lista alvo com o produto. Ela para no primeiro elo que falta e diz qual é. | `python -m contato.prova_de_fonte_fechada --fonte <fonte> --pasta <pasta>`, em `contato/prova_de_fonte_fechada.py` |
| Os testes | Nenhum fala com a nuvem. Eles cobrem o envio interrompido, o envio repetido, o arquivo que muda no caminho, o manifesto incompleto, a carga que grava só o contrato novo ou diferente, a que parou no meio e continua, duas rodadas ao mesmo tempo, a visita atrasada com um e-mail só, o `carga.json` de cada pasta, o e-mail da carga que falhou ou atrasou, um por pasta e por caso, o passo dos aditivos na noite sem pasta nova, a fonte que falha sem parar a outra, a prova parando em cada elo, e uma segunda fonte fechada inventada que percorre o mesmo caminho. | `tests/test_fonte_fechada.py`, `tests/test_envio_de_fonte_fechada.py`, `tests/test_carga_fonte_fechada.py`, `tests/test_prova_de_fonte_fechada.py` e `tests/fonte_fechada_apoio.py` |

### 1.11 O plano anual e as compras de um órgão, para o piloto de compras (18/12/2026)

Passos 9, 10 e 11 de `passos_base_e_sistema1_2026-12-18.md` (arquivo do escritório). O órgão é dado: o leitor recebe o CNPJ,
e nenhum programa traz o nome de uma cidade. Nada daqui foi publicado nem provado na nuvem em 18/12/2026, porque o banco do
piloto e a ligação dele às funções da nuvem (passo 2) ainda não existem.

| Peça | O que faz | Onde fica |
|---|---|---|
| O leitor do plano anual | Lê o plano anual de contratações de um órgão pela consulta `pca/atualizacao` do Portal, uma janela por ano-calendário (a consulta recusa mais de 365 dias), junta os itens que passam de uma página para a outra pelo par plano e número do item, e recusa a leitura quando a soma dos itens não é o total que o Portal disse ter. Medido em 18/12/2026: o plano de 2026 de Contagem tem 580 itens e R$ 1.643.502.889,79, e 427 deles vêm sem a secretaria que pediu. Não lê PDF: o caminho do Haiku depende da gravação das chamadas de IA (passo 3). | `contato/plano_anual.py`, `carga_mapa/pncp.py` (`montar_url_pca` e `Cliente.ler_url`) |
| O leitor das compras de um órgão | Lê as compras que um órgão publicou entre duas datas (no máximo 365 dias), uma modalidade por vez (as 13), com a mesma linha da captação mais ano, número e endereço da compra no Portal. A resposta por CNPJ levou 55 s numa página de 50, então o cliente é o da lista de contratos. | `contato/compras_do_orgao.py`, `carga_mapa/pncp.py` (`montar_url_compras_do_orgao`) |
| O esquema e a gravação | Cinco tabelas para o banco do piloto (plano, item, histórico de mudança, compra e conferência da leitura). A gravação compara cada plano com o que o banco tinha e escreve cada item novo, alterado ou retirado no histórico, e a segunda leitura sem mudança grava 0 linhas. As tabelas são a migração 0003 da pasta do piloto. | `contato/migracoes_compras/0003_plano_anual_e_compras_do_orgao.sql`, `contato/banco_do_piloto.py` |
| A rotina | Lê o plano do ano corrente (conferência mensal) e o do ano seguinte (o plano novo, quando sair), e as compras de 1º de janeiro até hoje. Falha do Portal sobe como exceção. O relógio e a função do banco do piloto existem (PR 159), mas a rotina ainda não está em `ROTINAS` de `compras_banco.py`: falta a lista de órgãos do cadastro (PR 157) e uma saída da função para o Portal. | `contato/rotina_do_piloto.py` |
| Os testes | Usam respostas gravadas do Portal em 18/12/2026 (580 itens do plano de 2026 em duas páginas, o plano de 2025 e 50 compras de pregão eletrônico, em gzip), o Postgres de teste e nenhuma rede. | `tests/test_plano_anual_e_compras_do_orgao.py` e `tests/fixtures/portal_orgao/` |

### 1.12 A ligação do plano à compra e ao contrato, para o piloto de compras (18/12/2026)

Passo 13 de `passos_base_e_sistema1_2026-12-18.md`. Sem modelo de IA, o órgão é dado, e o contrato de qualquer fonte entra
pela conversão para `Alvo` (hoje há a do Tribunal de Contas de Minas). Não foi provado na nuvem.

| Peça | O que faz | Onde fica |
|---|---|---|
| A ligação | Para cada linha viva do plano, procura compra e contrato do mesmo ano. Identificador primeiro (contrato que traz a chave da compra), comparação depois: secretaria (mesma, outra, parecida ou desconhecida), palavras do objeto, valor (até 110% da linha) e data. Só vira certa com a secretaria igual e o valor igual ao da linha, ou com texto forte de 3 palavras. Sinal mais fraco vira dúvida com o motivo escrito, e o resto não é gravado. Medido em 18/12/2026 nas 580 linhas de Contagem: 1 com contrato certo, 7 em dúvida, 572 sem ligação, 0 por identificador. | `contato/ligacao_do_plano.py` |
| Os contratos do Portal | O contrato da consulta pública do Portal (`/api/consulta/v1/contratos`) entra como segunda fonte, pela conversão `alvo_do_contrato_do_portal`, e traz a chave da compra (`numeroControlePncpCompra`). Compra certa ou em dúvida leva o contrato dela, com a mesma situação. Gravados 100 dos 308 contratos de Contagem em 2026 (2 páginas de 50). 13 deles apontam para as 50 compras gravadas, mas nenhuma linha do plano liga a essas compras, e a contagem das 580 linhas não mudou. | `contato/ligacao_do_plano.py`, `tests/fixtures/portal_orgao/contratos_portal_pagina1.json.gz` e `pagina2` |
| A leitura por IA | Sobre as linhas sem ligação certa que têm candidato (403 das 580), monta o pedido com a linha e até 5 candidatos e lê a resposta em JSON (certo, dúvida ou nenhum, com o motivo). Certo e dúvida viram ligação com o caminho `modelo`, e resposta fora do formato deixa a linha como estava. A primeira falha da chamada para a leitura. A chamada passa pela porta única do modelo (tarefa `ligar_plano`, modelo da instância, registro de cada chamada do PR 153), que só existe depois que o PR 153 entrar. Nenhuma chamada foi feita: os testes usam resposta simulada. Custo estimado das 580 linhas com o modelo de leitura barato (Haiku 5.5, na tabela de preços): ver a nota do ramo. | `contato/leitura_da_ligacao.py`, `tests/test_leitura_da_ligacao.py` |
| A tabela e a consulta do painel | `ligacao_do_plano_anual` (uma linha por linha do plano e candidato, com situação, caminho, pontos e motivo em JSON) e `situacao_das_linhas`, que devolve por linha a secretaria do plano, o estado (contrato, compra, em dúvida, sem ligação) e se a data desejada já passou. | `contato/migracoes_compras/0005_ligacao_do_plano_anual.sql`, `contato/ligacao_do_plano.py` |
| Os testes | As 580 linhas gravadas, as 50 compras gravadas e os 235 contratos de Contagem de 2026 do Tribunal (prefeitura e autarquias, com a unidade), mais casos pequenos de cada regra e a ida e volta no Postgres de teste. | `tests/test_ligacao_do_plano.py`, `tests/fixtures/portal_orgao/contratos_contagem_2026_tribunal.json.gz` |

## 2. O que ainda não existe

1. **O contrato assinado na nuvem, e a ata no lugar único.** O leitor lê a lista de contratos do Portal Nacional e
   grava na tabela `publicacao` desde 08/12/2026 (lista 1.1). A imagem do leitor, a mudança de banco número 7 e o
   pacote da função do banco sobem pela publicação da seção 1.7, com a mudança de banco antes do pacote. A chave é a
   variável `grava_contratos` do Terraform (`carga_mapa/terraform/variables.tf`), que vira `CARGA_GRAVA_CONTRATOS` na
   função em `carga_mapa/terraform/laco.tf` e está ligada desde 08/12/2026. Desligar é uma PR que volta o padrão para
   `false`. Falta a base encher: os 12 meses passados entram aos poucos, até 10 páginas por rodada, e só com o tempo
   que as compras deixam. Enquanto a releitura das compras dos últimos 30 dias ocupar a rodada inteira (487 e 532 dos
   600 segundos nas duas rodadas medidas em 08/12/2026), nenhum contrato entra. A leitura pede a função com 10 minutos de limite: com 120 segundos ela não
   pede página nenhuma, porque guarda 150 segundos para um pedido inteiro. Nenhum leitor grava ata, e as colunas de
   adesão e do endereço do documento estão vazias.
2. **O recálculo rodado na nuvem, a rotina que o chama sozinha e a marca da área de tecnologia.** A marca de produto
   existe no código desde 08/12/2026 (lista 1.4), e o treinamento de IA entrou nela como o produto `treino_ia`. Ela
   ainda não roda na nuvem: faltam a mudança de banco número 8, a permissão e o pacote novo da função do banco, que
   saem pela publicação da lista 1.7 quando este código entrar na linha principal. A publicação gravada antes disso
   fica sem marca até o recálculo rodar, e ele ainda não rodou na nuvem. Desde 13/12/2026 a publicação o chama
   sozinha, na primeira publicação deste código (a partir do retrato inicial do pacote, cerca de 4 minutos) e a cada troca de termo no
   catálogo (só as publicações que trazem o termo que mudou, operação `refazer_busca_dos_termos`, lista 1.4). Nenhum agendamento o chama fora da publicação. Nenhum alarme avisa quando a conta da marca de uma rodada traz falha:
   o número fica no resumo da rodada e no registro da função. A marca não olha quem compra o produto (prefeitura ou
   Câmara) nem a etapa da publicação, e a tabela `compra` continua sem produto. A marca da área de tecnologia não
   existe, e os termos dela ainda não têm bloco no catálogo.
3. **A situação do órgão rodando na nuvem, e o que ela ainda não enxerga.** A consulta da situação de cada órgão com
   cada produto existe no código desde 09/12/2026 (lista 1.4) e é calculada a cada leitura, sem tabela guardada. Ela
   roda na nuvem desde 09/12/2026, com o banco na versão 9 e as operações dela na função do banco. A situação "comprando agora" enxerga dispensa,
   pregão, concorrência e inexigibilidade, as modalidades que os dois leitores leem (item 5). O contrato assinado há mais de 12 meses e ainda
   valendo não aparece, porque o leitor só carrega os últimos 365 dias (item 9). Enquanto essa carga não fechar, todo
   órgão sem publicação marcada sai como "não lido ainda". A ata não entra em situação nenhuma, porque nenhum leitor
   grava ata. A compra que já fechou e ainda não tem contrato lido não muda a situação e fica só na lista de
   evidências. A secretaria e o fundo com CNPJ próprio só contam para a prefeitura quando estão no mapa de órgãos, e a
   regra que os reconhece no tipo `outro` olha a razão social. Nenhum programa chama a consulta ainda. As tabelas
   `contrato_potencial` e `progresso_da_leitura_por_data_e_fonte` têm esse nome desde a migração 0014, de 11/12/2026.
4. **O registro de leitura na nuvem e nas outras fontes.** A tabela `progresso_da_leitura_por_data_e_fonte` existe desde 08/12/2026 e o leitor
   de dispensa grava nela (lista 1.1), na nuvem desde 08/12/2026, quando a publicação aplicou a mudança de banco
   número 6, concedeu a permissão, trocou o pacote da função do banco e ligou a chave. Falta a linha por cidade e
   por ano das fontes lidas cidade por cidade, que ainda não têm leitor.
5. **A leitura das outras listas do Portal Nacional.** Desde 09/12/2026 o pregão, a concorrência e a inexigibilidade
   (a compra sem licitação porque só um fornecedor pode entregar) têm leitor próprio, na linha 'O leitor de pregão,
   concorrência e inexigibilidade'. Falta a ata de registro de preço. A lista de contratos é lida só
   por data de publicação (lista 1.1). Falta a lista de contratos por data de atualização: o
   contrato que muda depois de lido não é lido de novo pela lista. Para a prorrogação existe desde 09/12/2026 a
   conferência que relê o contrato marcado com produto e perto do fim, junto com os termos dele (lista 1.4), porque em
   1 dos 2 contratos prorrogados conferidos em 08/12/2026 o fim de vigência novo só aparecia na lista de termos (seção
   5). Desde 09/12/2026 essa conferência roda na nuvem uma vez por dia (lista 1.4). A função dela tem alarme
   próprio, que liga com 1 erro em 24 horas e manda e-mail desde 10/12/2026. A lista de termos de um contrato com aditivo foi vista em 09/12/2026: o
   termo traz dataVigenciaFim e tipoTermoContratoNome, e o identificador do tipo não vem. Por isso a rescisão só pode
   ser reconhecida pelo nome do tipo, e nenhuma apareceu ainda numa resposta. O contrato dos três dias
   abertos também espera o dia fechar para entrar.
6. **O lado em cada publicação.** A tabela `publicacao` guarda a esfera e o poder do órgão como o Portal escreve, e não
   guarda o lado (prefeitura, Câmara ou nenhum), que hoje sai da coluna `tipo` da tabela `orgao` (lista 1.3). A tabela
   `compra` continua sem esfera e sem poder.
7. **A releitura diária que grava.** A releitura do dia anterior guarda só o arquivo bruto, e a compra que só ela viu
   não chega à tabela.
8. **A leitura completa de todos os dias, na nuvem.** Em 3 dos 4 dias conferidos contra o Portal em 08/12/2026, a
   tabela `compra` tinha de 19% a 35% das dispensas publicadas (os números estão na seção 5). A causa foi achada no
   mesmo dia: o Portal entrega o fim da lista de um dia depois da meia-noite, e o leitor fechava o dia na primeira
   rodada depois da meia-noite. O leitor que mantém ontem e anteontem abertos chega à nuvem pela publicação da lista
   1.7. A releitura do dia com menos de 98% do total do Portal (lista 1.1) roda na nuvem desde 08/12/2026, com a chave
   `grava_publicacao` ligada, e fecha aos poucos, a cada rodada, os dias já lidos pela metade.
9. **A recarga das compras com mais de 30 dias e dos contratos com mais de 365.** A releitura do leitor enche o lugar
   novo com as compras dos dias fechados dos últimos 30 dias e com os contratos dos últimos 365, contados do dia em que
   ela for publicada na nuvem. O dia mais velho que isso não é relido por nenhum programa, e a tabela `compra` começa
   em 16/11/2026.
10. **Um programa que aja no aviso `compra.aberta`.** O aviso sai a cada compra aberta e só vai para o log.
11. **Leitor de contrato em outras fontes.** Diário oficial, portal de transparência e os outros tribunais de contas não
    têm leitor de contrato. A única fonte de compra é o Portal Nacional. O primeiro tribunal tem leitor e está na tabela
    comum (lista 1.9), e o caminho da fonte que só abre pelo navegador já serve para o próximo (lista 1.10).
12. **A nota de prioridade e a onda de cada cidade.** As colunas `nota` e `onda` da tabela `municipio` existem e
    estavam vazias nas 5.571 cidades em 08/12/2026.
13. **A conferência dos termos pelo Ramon.** Os 126 termos do catálogo entraram como sugestão de programa, com
    `conferido = false`, e nenhum foi conferido um a um por ele. As condições dos 33 termos com `entra_com_condicao` (a
    palavra que acompanha, a que exclui e o tipo de evidência) foram tiradas do texto de cada sugestão. Até 12/12/2026
    o produto `redacao_legislativa` tinha 3 termos, os três com `nao_entra`, e os produtos `crm` e `repositorio` não
    tinham termo. Nesse dia os 15 termos da lista 1.4 entraram pela aprovação dele da recomendação da oitava rodada da
    medição, e a redação legislativa só marca serviço feito por pessoas, porque nenhum dos 9 termos medidos achou
    sistema. O recálculo ainda não rodou na nuvem com esses termos. As duas regras que esperavam foram decididas em 08/12/2026: os
    produtos que contam como nossos são os 27 do catálogo, e a base guarda todo contrato público lido, com marca no
    que é da área de tecnologia. A medição de termos de busca de 02/12/2026 continua sem valer como regra.
14. **O resto do sistema nestas duas listas.** A porta única do modelo de IA, o preço de disputa
    e a carga das fontes de pessoa ainda não estão listados aqui. O envio de mensagens, a tabela das negociações e
    o Instagram não existem mais no código nem no banco: a migração 0012 (11/12/2026) apagou as 10 tabelas vazias
    deles (`varredura`, `post_instagram`, `oportunidade`, `conta_envio`, `mensagem`, `resposta`, `bloqueio`,
    `nao_contatar`, `interacao_instagram` e `seguidores_dia`), e saíram os módulos do envio, do pedido para não
    contatar, do Instagram e da oportunidade, com os testes deles. Cada um nasce de novo quando o sistema dele
    for desenhado. Até entrarem, o mapa dessas partes está no
    `README.md`, em `docs/arquitetura.md`, em `docs/banco_de_dados.md` e em `carga_mapa/README.md`.
15. **A migração do banco antes da imagem nova.** A função da migração existe (lista 1.7) e roda depois do
    `terraform apply`, então o leitor fica alguns segundos na imagem nova com o banco na versão anterior. Por isso o
    que depende de mudança de banco nasce atrás de chave desligada. Falta a ordem inversa, com a migração antes da
    troca da imagem. Falta também tirar do Mac a gravação da URL do dono na função, que hoje pede login de
    administrador quando a senha do dono troca, e tirar essa URL da variável de ambiente da função, porque dali ela
    chega ao estado do Terraform.
16. **O pacote da função porta pela publicação.** O workflow troca o pacote da função do banco a cada publicação
    (lista 1.7). A função porta, que recebe as mensagens, continua com o pacote que foi posto nela à mão, e as duas
    funções não estão no Terraform.
17. **O cache de camadas da imagem das fontes.** Desde 10/12/2026 a publicação só monta a imagem das fontes quando
    muda um arquivo que entra nela (o pacote `contato`, as instâncias, os requisitos, os programas da pasta
    `carga_mapa`, o dbt ou o Dockerfile), porque a etiqueta da imagem sai do conteúdo desses arquivos
    (`scripts/aws/etiqueta_fontes.py`). Quando monta, ainda é com emulação de arm64 e sem cache de camadas, e isso
    soma uns 6 minutos à publicação que mexe nesses arquivos.
18. **O teto de permissão dos papéis da carga.** O papel do GitHub escreve política em linha nos papéis da carga,
    porque o Terraform precisa disso. Falta o teto (permissions boundary) que limita o que essas políticas dão.
19. **A publicação que confere a CI do commit já fundido.** O workflow começa no push, junto com a CI do mesmo
    commit. A PR só entra com a CI verde, e nada confere de novo a CI da linha principal antes de publicar.

20. **A ordem de prioridade que usa a evidência da marca.** A marca guarda se o termo é do produto específico, de um
    pacote maior, da versão sem IA ou do serviço feito por gente. Nenhum programa lê esse campo, e as classes de
    prioridade ainda não existem.

21. **A publicação num comando só rodando sem ninguém chamar.** O `scripts/publica.py` roda no Mac, quando alguém
    chama. Nenhum workflow chama o programa depois do merge, e ele não roda o recálculo das marcas nem confere a
    função reserva.
22. **A visita diária de verdade e o arquivo novo do tribunal indo sozinho até a lista alvo.** O caminho já rodou uma vez
    com um arquivo real, em 16/12/2026, com o código da PR 148: a pasta de 11/12/2026 subiu pelo comando de envio às
    11:29 (8 arquivos, 346 MB, e o segundo envio não mandou nada), a carga inteira rodou no contêiner da nuvem e
    terminou às 13:36:39 (610.383 contratos e 546.820 aditivos e rescisões em 1.642,7 segundos), e a prova passou nos
    cinco elos com o contrato 3570189, da Câmara Municipal de Capelinha. Falta o programa diário entrar no site de
    verdade. A visita diária supõe que o número no endereço do pacote só muda quando o tribunal gera outro pacote, e o
    portal só foi visto num dia, então a segunda visita é que confere isso. O item 7 do cartão 2 fecha pelo critério
    que o Ramon aprovou em 17/12/2026: os aditivos chegando sozinhos à lista alvo na nuvem, o Mac entrando no site
    sozinho, a conferência das 21:00 rodando sozinha, e o aviso da rotina parada aparecendo no chat num teste real
    (`contato/prova_do_aviso_de_atraso.py`, com `--liga` e `--desliga`). A primeira troca do arquivo pelo tribunal é
    conferida quando acontecer, pelo aviso do arquivo novo da lista 1.8.
23. **A tarefa do Mac da fonte fechada ligada.** A tarefa do launchd está em `launchd/desligados/` e não foi carregada.
    Ainda não foi conferido se, chamado pelo launchd em vez do Terminal e com a tela bloqueada, o programa consegue
    comandar o Safari e se o `aws` consegue ler a chave do perfil `agentes` no cofre de senhas do Mac. A primeira visita
    baixa os cinco anos, perto de 370 MB, porque o estado que está no Mac é de um formato anterior.
24. **O que o download do Tribunal não teve testado de verdade.** A criação de uma janela de trabalho nova, para o dia
    em que a janela anotada não existir mais, nunca rodou no Safari. O teste que reprovaria um comando de trazer janela
    para a frente no texto do programa não foi escrito, porque a guarda de foco do Mac barra o arquivo que lista esses
    comandos. O teste que existe confere só que o comando termina minimizando a janela.
25. **A carga diária das fontes fechadas ligada.** A carga inteira do tribunal rodou no contêiner da nuvem em
    16/12/2026, em 1.642,7 segundos, dentro do teto de 3 horas. A comparação, que é o que roda nas noites seguintes,
    foi medida no mesmo dia num Postgres do Mac, com o arquivo de 11/12/2026 carregado e conferido de novo com outra
    data de pasta: os cinco anos levaram 39 segundos, contra 251 da carga inteira, e nenhum dos 610.383 contratos nem dos
    546.820 termos foi regravado. Ela ainda não rodou no contêiner, e quantos contratos mudam de um pacote do tribunal
    para o seguinte ainda não foi medido. O fluxo das 21:00 está com `fluxo_fontes_fechadas_ligado` em `true` desde 17/12/2026. O
    arquivo que chega depois das 21:00 entra na noite seguinte. Quando o fluxo não roda nenhuma noite, nenhum e-mail
    sai da nuvem, porque é a própria carga que manda os e-mails dela, e quem avisa é o `carga_nao_rodou` do chat.
    Sobre o relógio da comparação da lista 1.9: ele sempre volta ao começo da fila sem resultado, então
    uma fatia que passasse do teto de 10 segundos em toda chamada pararia a fila, e só o log da função do banco
    mostraria o erro, porque nenhum alarme olha esse caso.

22. **A inclusão do órgão vindo do contrato rodando sozinha, e a primeira carga da Receita com a seleção pelo tipo
    jurídico.** As duas operações de órgão de 12/12/2026 (lista 1.3) existem no código, e nenhuma agenda as chama: a
    inclusão só acontece quando alguém pede a operação. A seleção pelo tipo jurídico (item 5 da lista 1.3) está no
    código e nunca rodou na nuvem: a coluna `nome_e_registro_da_receita_discordam` continua vazia, os 507 órgãos em
    que o nome e o registro da Receita discordam e os outros 2.665 da seleção ainda não entraram no cadastro, e o
    telefone e o e-mail dos órgãos vindos do contrato ainda não chegaram. Isso acontece na carga mensal da Receita de
    16/12/2026, ou antes, pelo contêiner com `--entrada-de 2026-11`, que relê os pedaços de novembro que ainda estão
    no S3. A conferência é a contagem por tipo contra os números do item 5. A carga da Receita regrava a cidade, o
    tipo, o nome e a anotação do órgão que ela encontra, inclusive o que veio do contrato, e o tipo jurídico e a
    atividade de cada órgão continuam fora da tabela `orgao` (acréscimo da seção 5 do desenho, sem o sim do Ramon).
23. **As cidades de cada consórcio na nuvem.** A tabela `cidades_que_compoem_cada_consorcio`, as cinco operações
    `consorcios.*` e o job `carga_cidades_dos_consorcios` (item 6 da lista 1.3) existem no código e nada rodou na nuvem: a
    mudança de banco número 18 (a lista fechada com as fontes do Portal) não foi aplicada, e nenhum par foi gravado. O
    usuário restrito (o da função do banco e o da carga mensal) ganha SELECT, INSERT e UPDATE na tabela nova pela lista
    `ESCRITA` de `carga_mapa/permissoes.py`, que a operação `migrar` da função da migração aplica em toda publicação,
    como nas tabelas anteriores. Até a publicação que a traz, só o dono e o papel da consulta livre liam a tabela. A fonte do TCE-MG é preenchida rodando o leitor no Mac e mandando os pares pela
    operação `consorcios.gravar_cidades`, depois que a carga da Receita de dezembro puser os consórcios em `orgao`, e
    nenhuma agenda chama isso. A fonte do Portal roda sozinha no fim da carga mensal da Receita, a partir da primeira
    carga publicada com o job, e o contrato do Portal que o par de outro contrato prova (sem a palavra rateio) não foi
    conferido um a um na leitura de 12/12/2026.
26. **O que a lista alvo ainda não faz com a classificação dos contratos.** A consulta da situação lê a tabela
    `classificacao_do_contrato_potencial` no código desde 12/12/2026 (seção 1.4). A nuvem só passa a ler quando esse
    código for publicado, e a tabela de lá fica vazia até a carga das 7.609 linhas. Seis pontos seguem sem regra
    escrita em decisão do Ramon, e neles o código mantém o que fazia antes da tabela ou o comportamento mais simples:
    (a) o contrato lido como produto nosso em que o termo tem rótulo de pacote, de versão sem IA ou de serviço de gente
    segue o rótulo do termo, e o órgão fica no alvo com o critério de prioridade baixa.
    (b) a classificação lida por um termo diferente do que achou o contrato fica guardada e não entra, porque a
    regra que junta duas leituras do mesmo contrato não existe. Sem a linha do mesmo termo, o contrato vale como ainda
    não lido e entra como dúvida.
    (c) a compra lida pelo modelo recebe o tratamento do contrato com a mesma resposta (13/12/2026, com o modelo
    lendo a compra em andamento). Lida com dúvida, ela continua valendo como comprando agora e sai em
    `contrato_em_duvida` com a origem `leitura_em_duvida`, a mesma do contrato. Lida sem dúvida como módulo ou
    serviço de pessoas, ela não define a situação e vira critério de prioridade baixa enquanto está em andamento.
    Lida sem dúvida como fora, ela sai da linha. A compra ainda não lida segue valendo como comprando agora, sem
    anotação, porque a regra do objeto ainda não lido é só do contrato. Dois casos seguem o par mais próximo do
    contrato e esperam a palavra do Ramon: a compra de prioridade baixa que já fechou sai da conta, como o contrato
    de prioridade baixa que venceu, e a compra que fechou em dúvida continua em `contrato_em_duvida`.
    (d) o peso de cada rótulo, e o da dúvida, é da equação de prioridade, que é outro cartão. Palavras dele, 08/12/2026
    às 15:50:46: "a equação fica para o cartão da ordem de prioridade mesmo."
    (e) a dúvida vale igual com qualquer palpite e com qualquer rótulo do termo. O contrato em dúvida que já venceu
    conta como contrato vencido mesmo quando o palpite é módulo, serviço de pessoas ou fora, e mesmo quando o termo
    tem rótulo de pacote, de versão sem IA ou de serviço de gente. Sem a dúvida, esse mesmo contrato vencido sairia
    da conta. A frase dele de 13/12/2026 ("Contrato em dúvida que já venceu é contrato.") não separa esses casos.
    (f) a "ordem de compra" da frase dele de 13/12/2026 não tem filtro com esse nome no código. O empenho conta como
    contrato e passa pelos mesmos filtros de data, e a compra aberta vale como comprando agora (item c).
    O contrato lido como fora deixa de contar pela frase dele de 13/12/2026: "Para mim é óbvio que curso sem IA, outro
    assunto e coincidência de palavra fica fora." A regra mora numa constante só de `contato/situacao.py`
    (`CLASSIFICACOES_QUE_NAO_CONTAM`).
27. **A leitura diária pelo modelo da nuvem ligada.** O código existe desde 13/12/2026 (lista 1.7) e nasce
    desligado. Falta, nesta ordem: publicar, rodar o teste de 100 contratos à mão e ligar a variável
    `leitura_do_modelo_ligada`, cada passo com aviso ao Ramon antes. Cinco pontos esperam a palavra dele, e em cada um
    o código faz o mais simples:
    (a) o volume de 13/12/2026 não passa no teto. Os 2.417 pares sem resposta dão custo máximo de US$ 4,00 pela conta
    do lote (2 caracteres por token e 120 tokens de resposta por par), contra o teto de US$ 2,00, e o custo esperado é
    perto de US$ 2,24. Ligada hoje, a rodada para no teto e não pede nada. O corte por rodada existe e está em 0
    (variável `leitura_do_modelo_pares_por_rodada`): com 1.000, o volume sai em três dias de até US$ 1,66 cada.
    A primeira leitura sai pela chamada à mão com teto próprio de US$ 4,50 (Ramon, 13/12/2026: "6.9 sobe o teto.
    Quero pronto agora. Depois diminui o teto."), num lote só. Pela conta do código cabem 2.718 pares em US$ 4,50 e
    3.020 no limite duro de US$ 5,00. O volume de 2.417 foi medido antes de a compra em andamento entrar na fila, e
    o número de hoje só aparece no log da própria chamada, antes de qualquer gasto.
    (b) o lote do Bedrock aceita no mínimo 100 linhas. O dia com menos de 100 pares novos não pede nada, e os pares
    esperam juntar 100, valendo como contrato ainda não lido.
    (c) quando o texto do critério ganhar versão nova, o par que o modelo respondeu volta a ficar sem resposta e a
    resposta nova regrava a antiga. O par que uma pessoa respondeu com o modelo forte fica como está. Hoje só existe
    a versão 2026-12-13.
    (d) a compra em andamento ainda não lida vale como comprando agora sem anotação de dúvida, e os dois casos da
    compra que já fechou seguem o par do contrato (ponto 26, item c).
    (e) o texto do critério 2026-12-13 manda ler só os primeiros 400 caracteres do objeto, e a leitura diária segue
    isso. Ler o objeto inteiro pede versão nova do texto.
    A lista dos contratos em dúvida para a pessoa resolver com o modelo forte dela é outra peça, e nada soma o gasto
    dos trabalhos de um mesmo mês.
28. **O arquivo da leva grande de 13/12/2026 no pacote.** A carga das respostas dos agentes já lê o segundo arquivo
   (lista 1.3, item 7), mas o arquivo `classificacao_da_leva_grande_2026-12-13.jsonl` ainda não está em `contato/dados/`: os
   agentes estavam lendo os 24 lotes em 13/12/2026. Enquanto ele não entra, a carga grava só a leitura grande e
   responde o nome dele em `arquivos_ausentes`, e o teste do conteúdo dele fica pulado. Ele entra por um commit de
   quem montar, com `monta_carga.py --leva`, e passa a valer na publicação seguinte.
29. **O aviso de prefeitura pendente do leitor das assinaturas.** Desde 14/12/2026 o job sai com o código 75 quando o
   resumo traz `janelas_para_a_proxima` acima de 0 ou `portal_recusou` verdadeiro, e o e-mail do contêiner avisa. A
   rodada que lê todas as janelas e para no teto durante a leitura dos editais sai com `prefeituras_para_a_proxima`
   acima de 0, com código 0 e sem aviso.
30. **A carga da Receita sem o download do IBGE.** O `_carregar_receita` (`contato/jobs/carga_fontes.py`) lê o CNPJ de
   cada prefeitura no arquivo do Siconfi, que o download do IBGE traz no mesmo contêiner. Enquanto a carga não ler
   esse CNPJ no banco (a tabela `orgao` já tem as prefeituras), o código do download do IBGE não pode ser apagado.
31. **A leitura semanal do modelo forte nos contratos antigos.** A dúvida do contrato publicado antes de 10/12/2025
   fica fora do modelo forte (`O_MODELO_FORTE_LE`, em `contato/classificacao_do_contrato.py`). A rotina que, uma vez
   por semana, manda ao modelo forte só as dúvidas dos contratos antigos que vencem em até 120 dias ainda não
   existe. Ela usa o mesmo envio em lote com cache (`carga_mapa/segunda_em_lote.py`) e a regra de vencimento de
   `contato/situacao.py`.
32. **A vez do Portal na reserva diária, na conferência de prorrogação e na leitura das assinaturas.** Só o leitor de
   15 minutos, o de hora em hora e o leitor lento gravam a vez em `estado/portal_em_uso/`. O leitor lento se afasta das outras três
   pelo horário (das 6 às 12 de Brasília) e, na leitura das assinaturas, pelo histórico de execução. Quando a
   leitura das assinaturas começa fora do horário, o pedido do leitor lento que já saiu termina (até 55 segundos), e
   o seguinte não sai.
33. **O relógio do leitor lento depois do fim.** Quando o período termina, a função para de pedir, mas o relógio
   continua chamando a função vazia uma vez por hora até uma PR pôr `leitor_lento_contratos_ligado` em `false`.
34. **O aviso do leitor lento parado.** A recusa do Portal e a vez ocupada fecham a rodada com sucesso, e nenhum
   alarme lê o resumo. O leitor que fica dias sem avançar só aparece para quem abre o log da função.
30. **A atualização da tabela de municípios e do CNPJ das prefeituras.** Desde 14/12/2026 nenhum programa baixa o
   IBGE nem o Siconfi. Cidade nova, mudança de nome, população nova e troca de CNPJ de prefeitura só entram por
   mudança feita no banco, e um banco novo e vazio não tem comando que encha a tabela `municipio`.

## 3. Como o teste segura este documento

O teste é o arquivo `tests/test_o_que_existe.py`. Ele roda com a suíte inteira em dois lugares: no
`scripts/feature-finish.sh`, antes do push, e na CI do GitHub, que decide o merge.

1. **O que entra.** A lista dos arquivos que o ramo mudou desde o ponto em que saiu da linha principal. O teste pede
   esse ponto ao git (`git merge-base origin/main HEAD`) e compara a pasta com ele (`git diff --name-only`), o que pega
   também a mudança que ainda está sem commit.
2. **O que acontece.** O teste separa os arquivos de código. Conta como código todo arquivo dentro de uma pasta do
   repositório, fora as pastas `tests`, `docs`, `.github`, `.githooks` e `.claude`. Arquivo solto na raiz não conta, como
   o `requirements.txt` e o `README.md`. Por isso a PR automática de atualização de dependências continua passando sem
   mexer neste arquivo.
3. **O que sai.** Quando há código mudado e este arquivo não está entre os mudados, o teste reprova e lista o código
   que ficou sem o documento. A PR com teste reprovado não entra na linha principal.

Três detalhes fazem o teste valer na CI:

1. O trabalho `test` de `.github/workflows/ci.yml` baixa o histórico inteiro (`fetch-depth: 0`), porque a cópia rasa
   não tem a `origin/main` para comparar.
2. Na CI, quando a `origin/main` não existe, o teste reprova em vez de ser pulado. Fora da CI ele é pulado, para a
   suíte rodar numa cópia do código sem o git.
3. No push da linha principal e no push de etiqueta de versão, a comparação dá vazio e o teste passa.

O mesmo arquivo de teste confere a forma deste documento: as duas listas existem, nesta ordem, e todo caminho do
repositório citado entre crases na lista 1 é um arquivo ou uma pasta de verdade. Peça que muda de lugar sem a lista 1
ser corrigida reprova por esse segundo teste.

O limite do teste: ele confere que o arquivo mudou, e não confere se o texto novo está certo. Isso continua com quem
escreve e com a revisão automática, que comenta a PR.

### 3.1 O histórico de mudanças por arquivo e a suíte em paralelo (15/12/2026)

A seção de cada PR no histórico mora em `docs/mudancas/<ramo>.md`, e o `scripts/junta_mudancas.py` junta os arquivos no
topo do `CHANGELOG.md` (sem argumento) ou leva para o arquivo do ramo a seção que uma PR antiga escreveu no topo
(`mover`). O `tests/test_mudancas.py` reprova o ramo que muda as seções do `CHANGELOG.md` sem ser pela junção. O
`CHANGELOG.md merge=union` foi testado no GitHub em 15/12/2026 e não é respeitado (PRs de teste 143, 144 e 145).

O trabalho `test` da CI roda a suíte em paralelo (`pytest -n auto --dist loadfile`, com o `pytest-xdist` do
`requirements.txt`) e depois, em série, os testes com a marca `em_serie`, registrada no `pyproject.toml`. Hoje a marca
está só em `tests/test_busca_dos_termos_refeita.py`. O `scripts/feature-finish.sh` continua rodando a suíte em série.

## 4. Mudanças de código que não mexeram nas duas listas

Uma linha por PR, a mais nova em cima, com a data, o que mudou e os arquivos.

- 18/12/2026: o leitor do Tribunal de Contas de Minas (`contato/tce_mg.py`) lê o cadastro de unidades (`orgaoUnidade.csv`) e grava a secretaria de cada contrato em `unidade_codigo` e `unidade`, só na tabela do arquivo (migração 0027). A `publicacao` não muda. O contrato antigo ganha a unidade pelo comando `preencher-unidade` (operação `contratos_do_tribunal.preencher_unidade`), à mão, só para as cidades pedidas (`--cidades`, obrigatório). Nenhuma peça nova nem saiu. Arquivos: `contato/tce_mg.py`, `contato/lambdas/banco.py`, `contato/migrations/0027_unidade_do_contrato_do_tribunal.sql`.
- 18/12/2026: o cadastro em cascata e o acesso por secretaria do piloto de compras (passo 4): `contato/acesso_do_piloto.py` define as tabelas `prefeitura`, `setor`, `sistema`, `secretaria`, `usuario` e `processo` (migração 0004 de `contato/migracoes_compras/`), o login com senha em scrypt e bloqueio de 15 minutos depois de cinco erros seguidos, e a leitura em nome do usuário (`visao_do_usuario`, `cascata`, `processos`) pelo papel `compras_acesso` com a regra de acesso por linha do Postgres: a secretaria vê só os processos dela e o setor central vê os da prefeitura inteira. O cadastro de Contagem é dado em `contato/dados/cadastro_do_piloto_de_compras.json`, e os dois usuários fictícios de teste estão em `instancias/compras_piloto_usuarios_exemplo.json`. A função do banco do piloto (`contato/lambdas/compras_banco.py`) ganhou 3 operações `acesso.*`, e a função de migração faz o usuário restrito `compras_app` membro do papel `compras_acesso`. Arquivos: `contato/acesso_do_piloto.py`, `contato/dados/cadastro_do_piloto_de_compras.json`, `instancias/compras_piloto_usuarios_exemplo.json`, `contato/migracoes_compras/0004_cadastro_em_cascata_e_acesso_por_secretaria.sql`, `contato/lambdas/compras_banco.py`, `contato/lambdas/compras_migracao.py` e `tests/test_acesso_do_piloto.py`.
- 18/12/2026: toda chamada de IA do piloto de compras passa a ter onde ser gravada: `contato/chamadas_de_ia.py` define a tabela `chamada_de_ia` (passo, documento, tipo leitura, redação ou conferência, tarefa, modelo, tokens e custo, uma linha por chamada, as falhas com custo zero), o `RegistroDoPiloto` (que entra em `modelo.chamar(registro=)` sem mudar o gateway) e o relatório de custo por tipo, modelo e passo. A lista de tarefas e o modelo de cada uma passam a poder vir da configuração da instância (`[modelo.tarefas.<nome>]`, `modelo.tarefas_da_instancia`), e a tabela de preços ganhou o Opus 5.5 e o Fable 5.2. A função do banco do piloto (`contato/lambdas/compras_banco.py`) ganhou 4 operações `chamadas_de_ia.*`, e a tabela é a migração 0002 de `contato/migracoes_compras/`. Arquivos: `contato/chamadas_de_ia.py`, `contato/modelo.py`, `contato/precos_modelo.json`, `contato/lambdas/compras_banco.py`, `contato/migracoes_compras/0002_chamada_de_ia.sql` e `tests/test_chamadas_de_ia.py`.
- 18/12/2026: a tela do piloto de compras (passo 5), só a estrutura: `contato/tela_do_piloto.py` atende o login com e-mail e senha, a sessão por cookie assinado (só HTTPS, sem JavaScript, 8 horas), o botão de sair, a página inicial com a cascata prefeitura, setor de compras e os quatro sistemas, e a página inicial de cada sistema com os processos que o usuário pode ver. Ela não abre o banco: pede tudo às operações `acesso.*` da função do banco do piloto. As páginas são HTML sem aparência, que espera a especificação da interface. Sem `CONTATO_TELA_SEGREDO` a tela responde 503. Arquivos: `contato/tela_do_piloto.py` e `tests/test_tela_do_piloto.py`.
- 18/12/2026: o segundo pacote do piloto de compras de Contagem (tela, ligação do plano e cópia noturna dos contratos). A cópia roda numa função fora da rede privada, `carga-mapa-compras-copia` (`contato/lambdas/compras_copia.py`), que lê da `contato-venda-banco` (`contratos.ler_do_cliente`) e grava pela `carga-mapa-compras-banco` (`contratos_do_cliente.gravar`) todo dia às 03:00 de Brasília, porque as duas funções de banco ficam na rede privada e uma não alcança a outra. A migração 0005 do piloto é a `ligacao_do_plano_anual` e a 0006 é a da cópia. A publicação prova a tela só pelo código de resposta (403 sem o cabeçalho do repasse, 200 com ele quando o segredo existir). Nota: `docs/mudancas/segundo-pacote-piloto-compras-2026-12-18.md`.
- 10/12/2026: a publicação monta também a imagem das fontes (a tarefa `carga-mapa-fontes` do contêiner), com a mesma etiqueta da imagem do leitor. Antes de o Terraform apontar a tarefa para ela, o workflow baixa a imagem e o Python dela importa a carga, e depois do apply ele confere que a definição de tarefa aponta para a imagem nova. A revisão nova da definição de tarefa deixa de contar como destruição no `scripts/publica.py`. A conferência das compras abertas ganhou rodízio: a fila sai da compra gravada há mais tempo e toda compra relida é gravada, então a rodada seguinte continua de onde a anterior parou, com o mesmo tempo e os mesmos pedidos. Arquivos: `.github/workflows/publica.yml`, `scripts/publica.py`, `contato/compra_aberta.py`, `carga_mapa/prorrogacao.py`, `tests/test_compra_aberta.py`, `tests/test_publica.py` e `tests/test_alarmes.py`.
- 10/12/2026: a carga do SAPL (os vereadores das Câmaras) grava em transações de 50 vereadores em vez de uma transação por UF, que segurava a trava única de escrita por até 26 segundos e, com seis contêineres em fila, fazia a função do banco morrer no limite de 15 segundos. Arquivos: `contato/fontes/sapl.py` e `tests/test_fontes_sapl.py`.
- 11/12/2026: a conferência da publicação (`scripts/publica.py`) passou a usar o perfil `agentes` como padrão, no lugar do login do administrador, que vence em 12 horas e tinha parado a conferência da PR 76. O perfil pedido com a sessão vencida cai sozinho no perfil `agentes`, e o `tests/test_perfil_aws.py` reprova a volta do padrão antigo.
- 13/12/2026: o trabalho da publicação passou para uma máquina arm64 do GitHub (`runs-on: ubuntu-24.04-arm` no `.github/workflows/publica.yml`), e a imagem das fontes é montada sem emulação: 50 s na rodada de medição 49138132605, contra 270 a 452 s nas 8 publicações de 12/12/2026 que a montaram. O comando da publicação ganhou o porteiro (`scripts/porteiro_leitores.py`) no lugar da espera pelo minuto certo, consulta o GitHub de 5 em 5 s e escreve quantos segundos se passaram do comando até o código no ar.
- 14/12/2026: o download do IBGE desiste em menos de 1 minuto quando o servidor não abre conexão (2 tentativas, 20 s no geoftp e 60 s no Siconfi) e o comando sai com o código 75, que a varredura lê para pular o download das outras UFs. As 7 tarefas do SAPL deixaram de depender da tarefa `ibge` no fluxo diário, e o `sapl coletar` lê os nomes dos municípios na tabela `municipio` quando o IBGE do dia não está na pasta. Em 14/12/2026 o geoftp ficou sem conexão, a tarefa `ibge` bateu duas vezes no teto de 1 hora e o resto do fluxo diário não rodou. Arquivos: `contato/fontes/ibge.py`, `contato/fontes/sapl.py`, `carga_mapa/fontes.py`, `carga_mapa/fluxos/carga_diaria.yaml.tftpl`, `docs/runbook.md`, `tests/test_fontes_ibge.py`, `tests/test_fontes_sapl.py` e `tests/test_carga_mapa.py`.
- 14/12/2026: o leitor das assinaturas dos editais do Portal (`carga_pncp_assinatura`) ganhou teto de 50 minutos por rodada (`--teto-minutos`): a consulta das compras para de pedir aos 35 minutos e a leitura das prefeituras aos 50, o job fecha com sucesso e o resumo diz quantas janelas e quantas prefeituras ficaram para a rodada seguinte. A consulta das compras tenta cada pedido 3 vezes em vez de 6. Em 13/12/2026 a tarefa foi derrubada duas vezes pelo teto de 1 hora do Airflow sem servidor. Arquivos: `contato/fontes/pncp_assinatura.py`, `contato/jobs/carga_pncp_assinatura.py`, `carga_mapa/fluxos/carga_diaria.yaml.tftpl`, `tests/test_pncp_assinatura.py` e `tests/test_carga_pncp_assinatura.py`.
- 14/12/2026: o leitor das assinaturas dos editais do Portal para de pedir na primeira recusa (HTTP 403 ou 429, ou página no lugar do JSON), sem nova tentativa, e nenhuma janela da consulta some calada: a perdida, a recusada e a que o teto não deixou pedir ficam gravadas em `pncp_assinatura.consulta` e a rodada seguinte começa por elas. A pausa da consulta subiu de 0,3 s para 1 s e dobra, até 8 s, a cada rodada com recusa. O resumo ganhou `portal_recusou`, `recusas`, `portal_pediu_espera`, `janelas_pendentes_da_rodada_anterior`, `janelas_pendentes_fora_do_periodo`, `pausa_da_consulta_s` e `pausa_da_proxima_consulta_s`. Em 14/12/2026 a consulta recebeu HTTP 429, o leitor insistiu, e o resumo fechou com 245 erros, 75 pedidos perdidos, 32 janelas perdidas e `janelas_para_a_proxima` 0. Arquivos: `contato/fontes/pncp_assinatura.py`, `contato/jobs/carga_pncp_assinatura.py`, `tests/test_pncp_assinatura.py`, `tests/test_carga_pncp_assinatura.py` e `docs/runbook.md`.
- 14/12/2026: a tarefa `ibge` saiu do fluxo diário, e as 7 tarefas do SAPL deixaram de baixar o IBGE no contêiner delas. O `sapl coletar` lê os nomes dos municípios na tabela `municipio`, e nenhuma tarefa do fluxo diário pede nada ao IBGE. O código do download (`contato/fontes/ibge.py`) e a fonte `ibge` da varredura ficaram, porque a carga mensal da Receita lê do arquivo do Siconfi o CNPJ de cada prefeitura (`_carregar_receita`, em `contato/jobs/carga_fontes.py`). Arquivos: `carga_mapa/fluxos/carga_diaria.yaml.tftpl`, `carga_mapa/fontes.py`, `tests/test_carga_mapa.py` e `docs/runbook.md`.
- 14/12/2026: o download do IBGE e do Siconfi foi apagado (`contato/fontes/ibge.py`, a fonte `ibge` do `carga_fontes` e da varredura, a variável `CONTATO_IBGE_ORIGEM` da tarefa do Fargate e o `tests/test_fontes_ibge.py`). A carga mensal da Receita lê o CNPJ de cada prefeitura na tabela `orgao` (`receita.prefeituras_do_cadastro`) e para com erro quando uma cidade está sem prefeitura ou com mais de uma. Na conferência de 14/12/2026 os 5.570 CNPJs do arquivo do Siconfi de 13/12/2026 eram os mesmos 5.570 da `orgao`, nas 27 UFs. A tabela `municipio` e as migrações ficaram como estavam. Arquivos: `contato/fontes/receita.py`, `contato/fontes/sapl.py`, `contato/jobs/carga_fontes.py`, `carga_mapa/fontes.py`, `carga_mapa/terraform/fontes.tf`, `tests/cadastro_apoio.py`, `tests/test_fontes_receita.py`, `tests/test_carga_fontes.py`, `tests/test_carga_mapa.py`, `docs/runbook.md` e `README.md`.
- 14/12/2026: o leitor das assinaturas do Portal sai com o código 75 quando a rodada deixa janela da consulta para a próxima ou quando o Portal recusa (decisão 1014 do registro do Escritório), depois de gravar tudo, de escrever o resumo e de fechar a linha do histórico como ok. O contêiner que para com código diferente de 0 vira e-mail pela regra `tarefa_parou_com_erro`, que já existia, e nenhum recurso, regra ou permissão nova foi criado. A leitura não mudou. A tarefa não tem nova tentativa (`retries: 0`, entrada 1016 do registro): depois de uma recusa a leitura não volta ao Portal, as janelas ficam para a carga seguinte e a execução do dia aparece como falha, com 2 e-mails (o do contêiner e o da regra `fluxo_falhou`). O dbt não depende do leitor. Na carga das 13:33 de 14/12/2026 a leitura leu 5.086 compras, levou uma recusa 429 e deixou 16 janelas, com a tarefa em SUCCESS e sem aviso. Arquivos: `contato/jobs/carga_pncp_assinatura.py`, `carga_mapa/fluxos/carga_diaria.yaml.tftpl` (o comentário e o `retries` da tarefa), `tests/test_carga_pncp_assinatura.py`, `tests/test_carga_mapa.py` e `docs/runbook.md`.
- 15/12/2026: a data de publicação que o arquivo de um tribunal traz (o dia em que o órgão publicou o contrato no diário dele, coluna `publicado_em` da tabela do arquivo) passa a entrar na coluna comum `publicada_em` da `publicacao`, na gravação e no `levar`, e o contrato de tribunal deixa de chegar lá sem data. O dia vai como veio, com a hora 00:00 que o formato da coluna pede (`db.dia_em_coluna_de_hora`, que serve a qualquer fonte que só diz o dia), e a data futura, a antiga e a vazia não são mexidas. Quem lê a `publicada_em` (a condição da fila do modelo forte e a medição de atraso por fonte) lê a data dessa fonte sem mudança no leitor. Sem migração. O contrato que já estava na tabela comum só ganha a data quando o `levar` rodar de novo, e em 15/12/2026 nada disso foi publicado nem carregado na nuvem. Arquivos: `contato/db.py`, `contato/tce_mg.py`, `tests/test_dia_de_publicacao_na_coluna_comum.py`, `tests/test_tce_mg.py` e `docs/banco_de_dados.md`.

## 5. Números medidos em 08/12/2026

Os números saíram do levantamento da base de contratos, que está fora deste repositório, em
`/Users/ramonmoreira/Desktop/empregabilidade/estrategia/escritorio_2026-10/captacao_base_contratos_desenho_2026-12-08.md`.
O banco da nuvem foi lido às 07:30:55, pela conexão só de leitura, e o Portal Nacional às 07:32.

| O que foi medido | Número |
|---|---|
| Cidades na tabela `municipio` | 5.571 |
| Órgãos na tabela `orgao` | 49.429, dos quais 5.570 são prefeituras e 5.416 são Câmaras |
| Compras na tabela `compra` | 26.396, todas de dispensa, lidas de 16/11 a 08/12/2026 |
| Cidades e órgãos com compra | 2.732 cidades e 5.001 órgãos |
| Prefeituras com compra | 2.215 das 5.570 (40%), com 13.378 compras |
| Câmaras com compra | 704 das 5.416 (13%), com 1.500 compras |
| Compras de órgão que o mapa não tem | 7.791 |
| Compras com o link do sistema de origem vazio | 17.091 (65%) |
| Pessoas e canais de contato | 77.456 linhas em `pessoa` e 162.088 em `forma_de_contato` |
| Tamanho | A tabela `compra` ocupa 14 MB, e o banco inteiro 123 MB de um disco de 20 GB |
| Versão do banco da nuvem | 5, aplicada em 17/11/2026 |

O buraco da leitura, medido pela mesma lista que o leitor lê:

| Dia | O Portal publicou | A tabela tem | Parte que a tabela tem |
|---|---|---|---|
| 01/12/2026 | 2.895 | 560 | 19% |
| 03/12/2026 | 2.942 | 2.946 | 100% |
| 04/12/2026 | 2.510 | 742 | 30% |
| 07/12/2026 | 2.389 | 838 | 35% |

Outros quatro dias úteis têm contagem baixa na tabela e não foram conferidos contra o Portal: 24/11 tem 1.274, 26/11
tem 1.500, 27/11 tem 1.182 e 30/11 tem 1.079. Os dias de contagem mais alta têm de 1.913 a 3.153.

A lista de contratos do Portal foi medida em 08/12/2026, pela API pública de consulta, sem credencial:

| O que foi medido | Número |
|---|---|
| Contratos publicados por dia, em 6 dias de semana de 12/2025 a 10/2026 | De 7.918 a 9.709, com média de 9.057, o que dá de 16 a 20 páginas de 500 |
| Maior página aceita | 500 contratos. Com 501 o Portal recusa o pedido |
| Tempo de um pedido | De 17 a 43 segundos, tanto na página de 10 contratos quanto na de 500 |
| Uma página de 500 contratos de 04/12/2026, lida do Mac às 15:57 de 08/12/2026 | 858 mil bytes, em 19,8 segundos, e 1,9 MB na memória depois de lida. O dia tinha 8.820 contratos, em 18 páginas. O pedido de 100 linhas à função do banco tem 125 mil bytes |
| A memória e a gravação, nos registros da nuvem de 08/12/2026 | As 13 rodadas do leitor usaram de 96 a 103 MB dos 256 MB da função. As 48 chamadas à função do banco levaram no máximo 0,42 segundo cada uma, o que dá perto de 21 segundos para as 50 chamadas de um lote de 10 páginas |
| Uma página de 500 contratos de 25/08/2026 | 245 empenhos e 236 contratos. 473 com fornecedor empresa e 27 com pessoa física. Os 500 com a compra de origem e com o fim de vigência. 384 de órgão municipal |
| A lista por data de atualização | 13.473 contratos em 01/12/2026, e 156 dos 500 primeiros tinham sido publicados antes de 01/09/2026 |
| A prorrogação em 4 contratos antigos | As duas listas devolveram o mesmo registro. Dos 2 com prorrogação de prazo, 1 já mostrava o fim de vigência novo, e o outro só na lista de termos do contrato |
| Os 12 meses passados na leitura | Perto de 4.500 páginas, estimadas por uma amostra de 15 dias do registro de leitura: uns 247 dias úteis a 17 páginas, 12 feriados a 4 e 104 dias de fim de semana a 1,2. A conta anterior, de 5.100 páginas, dava uns 6 a 7 dias com 10 páginas por rodada e 96 rodadas por dia, e uns 19 dias com 4 páginas por rodada. Na mesma proporção, as 4.500 páginas dão uns 5 a 6 dias e uns 17 dias |

O fim de semana foi medido na lista de dispensas, pelo registro de leitura da nuvem, em 08/12/2026: o sábado
05/12/2026 teve 40 compras e o domingo 06/12/2026 teve 31, contra 2.510 na sexta 04/12/2026. Na lista de contratos
o fim de semana foi medido em 6 dias, pelo mesmo registro, em 08/12/2026: cada dia teve de 59 a 610 contratos, o que
dá 1 ou 2 páginas de 500. Os 104 dias de fim de semana de 12 meses dão perto de 120 páginas, em vez das 350 que a
conta anterior supunha. O registro de leitura da lista `contrato` mede cada dia que a leitura de contratos fecha.
