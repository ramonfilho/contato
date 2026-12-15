# Mudanças

Uma linha por mudança, a tag mais nova em cima (engenharia, seção 3.12). Desde 15/12/2026 a PR não escreve neste
arquivo: ela escreve a seção dela em `docs/mudancas/<ramo>.md`, e o `python scripts/junta_mudancas.py` traz as seções
para cá. O que entrou depois da última junção está em `docs/mudancas/`.

## Sem tag, 15/12/2026 (branch conferencia-de-vencimento-qualquer-fonte-2026-12-15)

**O contrato repetido em duas fontes não vai ao modelo de novo.** A regra é de 15/12/2026: "mas no caso, só os
contratos que não são repetidos, né? Independente da fonte, se o contrato é repetido, não justifica re-classificar ele."

- A fila do modelo (`contato/classificacao_do_contrato.py`, `sem_resposta`) deixa fora o contrato que a comparação
  entre fontes ligou a uma cópia com a marca do mesmo produto. Das cópias sem resposta vai só a de menor chave (fonte e
  chave_origem), e a cópia que já tem resposta dispensa a leitura das outras.
- A conferência de vencimento (`contato/situacao.py`, `_HERDADA`) dá ao contrato sem classificação própria a
  classificação da cópia ligada, do mesmo produto. A evidência ganhou o campo `classificacao_herdada_de_copia`.
- O contrato de fonte que se compara com outra (a fonte tem linha em `comparacao_do_contrato_com_outra_fonte`) espera o
  resultado da comparação dele antes de ir ao modelo. A fonte que ninguém compara do lado dela segue como antes.
- O contrato que a comparação não julga tem duas constantes, num ponto só do código. O de órgão sem CNPJ vai ao modelo
  (`O_ORGAO_SEM_CNPJ_VAI_AO_MODELO = True`, decisão de 15/12/2026 às 11:17: "3.7- se for esse o custo, pode lançar.").
  O não achado sem data de assinatura fica fora da fila, sem gasto, até ter decisão
  (`O_CONTRATO_SEM_DATA_DE_ASSINATURA_VAI_AO_MODELO = False`).
- A primeira página de `classificacoes.sem_resposta` traz `fora_da_fila`, com os pares que cada regra segurou
  (`repetidos`, `esperam_a_comparacao`, `a_comparacao_nao_julga`).
- Sem migração: as ligações saem da chave primária e do índice pela outra fonte da migração 0023
  (`contrato_entre_fontes.ligadas_a`, usada pela conferência e pela fila).

- A conferência de vencimento (`contato/situacao.py`) passa a valer para contrato de qualquer fonte da tabela
  `publicacao`. A fonte fica escrita só na regra do período lido (`FONTE_DO_PERIODO_LIDO`, antes `FONTE`), que continua
  medida nas listas diárias do Portal, e cada lista de `_LISTAS` leva a fonte dela na linha.
- O contrato rescindido com data vale como encerrado na data da rescisão (coluna `rescindido_em`, palavras do Ramon de
  15/12/2026: "5- Entra."). Antes da data ele segue os filtros de tem e vence, e depois dela conta como contrato
  vencido. O rescindido sem data continua vencido desde já.
- O mesmo contrato em duas fontes: a consulta lê `comparacao_do_contrato_com_outra_fonte` nos dois sentidos, usa a
  maior data de fim entre as cópias ("Quando as cópias discordam na data de fim, vale a maior.") e conta o par como um
  contrato só, ficando com a linha de menor chave. As duas linhas continuam na tabela. A evidência ganha
  `rescindido_em` e `copias_em_outra_fonte`.
- A marca de produto deixa de ter lista de fontes: `FONTES_COM_MARCA_DE_PRODUTO` saiu de `contato/marca.py`, e o
  contrato de qualquer fonte que casa com um termo entra na fila da leitura pelo modelo. O leitor de tribunal marca
  cada contrato que grava ou leva para a `publicacao`, na mesma transação (`marca.marcar_as_gravadas`), e a resposta
  dele traz `marcas` e `erro_marca`.
- A leitura diária em lote divide a fila que não cabe no teto de US$ 2,00, em vez de parar com `parou_no_teto`: a
  rodada pede os pares do começo da fila que cabem no teto (`cabem_no_teto`) e o resto fica para o dia seguinte. A
  rodada só para quando nem o mínimo de 100 pares do lote cabe. O modo direto já dividia pelo gasto do dia. O aviso
  do pedido ao modelo deixa de dizer que o texto veio do Portal.
- A operação nova `situacao_do_orgao.contratos_por_fonte` da função do banco conta os contratos da conferência por
  fonte e por situação (tem, vence e contrato vencido). É a prova de que a fonte de tribunal chegou à conferência.
- Nenhuma migração de banco nesta entrega.

## Sem tag, 15/12/2026 (branch contas-de-prova-em-fatias-2026-12-15)

- As duas contas de prova da tabela comum passam a andar em fatias pela chave primária e a devolver `proxima`:
  `contratos.contar_por_fonte` (a `publicacao` por fonte e etapa, e as comparações entre fontes) e
  `termos_do_contrato.contar`, com a `contratos_do_tribunal.contar_termos` por cima. Em 15/12/2026 a conta da
  `publicacao` inteira num pedido só foi cortada pelo banco aos 12 segundos, depois que a tabela recebeu 610.383
  contratos de uma fonte, e a mesma contagem em pedaços pela chave respondeu em até 1,94 segundo por pedaço.
- Cada pedido lê lotes de 5.000 linhas (campo `limite`, até 50.000), para de abrir lote aos 4 segundos e tem cada
  leitura cortada aos 5 segundos. A peça comum (`contato/contagem_em_fatias.py`) não sabe o nome de tabela nem de fonte.
- `python -m contato.tce_mg contar` e `python -m contato.tce_mg termos` somam as fatias e imprimem a mesma resposta de
  antes, com o andamento na saída de erro. `contar` ganha `--fonte` e os dois ganham `--lote`. Quando uma fatia volta
  com erro, a resposta traz `parou_por` e a soma até ali. Nenhuma migração entrou.

## Sem tag, 15/12/2026 (branch carga-tribunal-espera-e-retoma-2026-12-15)

- `python -m contato.tce_mg levar` ganha `--depois-de <chave>`, que começa a rodada na posição impressa como `proxima`
  pela rodada anterior. Antes o comando fixava o início da tabela, e em 15/12/2026 cada relançamento regravou as
  fatias já levadas (112 na primeira tentativa, 106 na segunda).
- A fatia acima de `--teto-da-fatia` deixa de encerrar a carga. Ela já gravou, e o comando espera e pede a seguinte. A
  chamada que falha por tempo (o limite de 15 s da função do banco, a leitura do `aws` ou um teto do banco) faz o
  comando esperar e pedir a mesma fatia. A espera começa em `--espera` (30 s), dobra a cada fatia lenta ou falha
  seguida e não passa de 300 s. Com `--tentativas` seguidas (8, que somam 22 min e 30 s de espera, contra a janela
  lenta de 16 minutos medida em 15/12/2026), ou com um erro que não é de tempo, o comando para com código 1 e imprime
  a posição e o comando inteiro de retomada (`retomar_com` no resultado).
- Cada linha do registro do `levar` sai com o dia e a hora, e o resultado traz `comecou_em` e `terminou_em`.
- O `DestinoLambda` passa a dizer o motivo quando a função morre antes de responder (`errorMessage` e `errorType` do
  serviço da AWS). Antes o erro saía como "None: None", e o limite de tempo da função não dava para reconhecer.
- Sem migração e sem mudança na função do banco: a operação `contratos_do_tribunal.levar_para_a_tabela_comum` já
  recebia `depois_de`. O comando `comparar` continua parando na primeira fatia lenta, como antes.

## Sem tag, 15/12/2026 (branch aditivo-e-rescisao-de-qualquer-fonte-2026-12-15)

- A migração 0024 cria `termo_do_contrato`, o lugar único do aditivo e da rescisão de contrato de qualquer fonte, com a
  fonte na linha, e põe na `publicacao` a coluna `rescindido_em`. Palavras do Ramon, 15/12/2026: "O aditivo de qualquer
  fonte mora num lugar só, também com a fonte na linha." e, sobre a rescisão, "5- Entra."
- A peça única da ligação (`contato/termo_do_contrato.py`, `ligar`) refaz na `publicacao`, a cada gravação de termo ou de
  contrato, o fim pelos aditivos, a contagem de aditivos, se o contrato foi rescindido e a data da rescisão, com os
  termos de todos os anos. A data que vale entre vários aditivos mora em `DATA_QUE_VALE_ENTRE_OS_ADITIVOS` (a maior:
  "4- Maior data."), e a data fica como veio, sem teto ("6- Pode manter a data absurda original do aditivo.").
- O leitor de tribunal (`contato/tce_mg.py`) entrega os aditivos (termoContrato.csv) e as rescisões (resContrato.csv)
  de cada cidade antes dos contratos dela, pela operação nova `termos_do_contrato.gravar`. O termo sem contrato na base
  fica guardado e é ligado quando o contrato chega. `carregar --so-termos` grava só os termos, e
  `python -m contato.tce_mg termos` conta (operações `termos_do_contrato.contar` e
  `contratos_do_tribunal.contar_termos`).
- O contrato levado para a tabela comum deixa de copiar da tabela do arquivo a conta de aditivos e de rescisão feita
  dentro do pacote do mesmo ano. A tabela do arquivo fica como estava. A conferência de prorrogação do Portal não muda.
- Esta entrega refaz, com tabela e chave comuns, a lógica da PR 133 (aditivo entre anos na tabela do Tribunal), que
  fica aberta com a nota de qual PR a substitui.

## Sem tag, 15/12/2026 (branch contrato-de-tribunal-na-tabela-comum-2026-12-15)

- O contrato lido do arquivo de um tribunal passa a entrar na tabela comum `publicacao`, com a fonte na linha
  (`tce_mg` para o Tribunal de Contas de Minas). Palavras do Ramon, 12/12/2026: "Se é contrato, tem que ficar na mesma
  tabela dos outros contratos, diferenciando por fonte." A gravação (`contratos_do_tribunal.gravar`) leva cada contrato
  na mesma transação, e a operação nova `contratos_do_tribunal.levar_para_a_tabela_comum` leva, em fatias de até 500,
  os que já estavam na tabela do arquivo, sem reler arquivo. A tabela do arquivo não é apagada nem esvaziada.
- A migração 0023 cria `comparacao_do_contrato_com_outra_fonte`, que liga o mesmo contrato lido em duas fontes. O
  resultado da comparação com o Portal (o resultado, a linha correspondente e a regra que casou) passa a ser gravado
  também nela, sem nome de fonte em coluna.
- O contrato de fonte nova não recebe marca de produto: `FONTES_COM_MARCA_DE_PRODUTO` (`contato/marca.py`) tem só
  `pncp`. Sem a marca, ele não entra na fila da leitura pelo modelo, na situação do órgão nem na conferência de
  prorrogação. A carga não dispara chamada ao modelo.
- A lista dos órgãos sem publicação (`contato/orgao_sem_publicacao.py`) passa a olhar só a fonte do período lido, e o
  contrato de outra fonte não tira o órgão dela.
- A operação nova `contratos.contar_por_fonte` (`python -m contato.tce_mg contar`) conta as linhas da `publicacao` por
  fonte e etapa, e as comparações entre fontes por resultado. É a prova depois da carga.
- Nada foi publicado, migrado ou carregado na nuvem por esta mudança.

## Sem tag, 14/12/2026 (branch saida-com-sobra-assinaturas-2026-12-14)

- O leitor das assinaturas dos editais do Portal (`contato/jobs/carga_pncp_assinatura.py`) passa a sair com o código 75
  quando o resumo da rodada traz `janelas_para_a_proxima` acima de 0 ou `portal_recusou` verdadeiro (decisão 1014 do
  registro do Escritório). Antes do código ele grava tudo, escreve o resumo e fecha a linha do histórico como ok. A
  rodada sem sobra continua saindo com 0, e o job que cai com exceção continua saindo com 1.
- O aviso usa o que já existia: o contêiner que para com código diferente de 0 vira e-mail pela regra
  `tarefa_parou_com_erro`, pelo tópico `carga-mapa-alerta`. Nenhum recurso, regra ou permissão nova. Na carga das 13:33
  de 14/12/2026 a leitura leu 5.086 compras, levou uma recusa 429 às 13:52:01 e fechou com `janelas_para_a_proxima` 16,
  com a tarefa em SUCCESS e sem aviso nenhum.
- A leitura não mudou (pausas, janelas e retomada). O que muda é o que o fluxo diário faz com o código: a tarefa
  não tem nova tentativa (`retries: 0`, entrada 1016 do registro): depois de uma recusa a leitura não volta ao Portal e
  as janelas ficam para a carga seguinte. A execução aparece como falha no dia da recusa, com 2 e-mails (o do
  contêiner e o da regra `fluxo_falhou`).
- O dbt e as outras tarefas do fluxo não dependem do leitor, e o teste novo de `tests/test_carga_mapa.py` segura isso.
  O arquivo do fluxo (`carga_mapa/fluxos/carga_diaria.yaml.tftpl`) mudou no comentário e no `retries` da tarefa `carga_pncp_assinatura`, que passou de 1 para 0.
- Custo: nenhum. Não há recurso novo, e o e-mail sai pelo tópico que já existia.

## Sem tag, 14/12/2026 (branch leitor-lento-log-e-vez-2026-12-14)

- O leitor lento dos contratos antigos passa a escrever no próprio grupo de log. Na primeira rodada do relógio, em
  14/12/2026 às 15:43, a função gravou 410 contratos e o grupo `/aws/lambda/carga-mapa-leitor-lento-contratos` ficou
  com 0 fluxos, sem a linha de resumo. A causa: a função usa o papel dos leitores, e a declaração `Log` da política
  dele (`carga_mapa/terraform/laco.tf`) listava só os grupos das outras cinco funções. A declaração ganhou uma linha,
  o grupo do leitor lento, com as duas ações que ela já tinha (`logs:CreateLogStream` e `logs:PutLogEvents`).
- O leitor lento passa a gravar a própria rodada na vez do Portal, em `estado/portal_em_uso/leitor_lento_contratos.json`,
  com a hora em que começou e terminou, como o leitor de 15 minutos e o de hora em hora já faziam. Até aqui ele só
  lia os registros dos outros dois, e por isso a pasta não tinha arquivo dele. Nenhum leitor espera por esse registro:
  quem se afasta continua sendo só o leitor lento, e o arquivo serve para conferir as três rodadas lado a lado.
  Nenhuma permissão mudou para isso, porque o papel já grava em `estado/`. Desligado, ele não grava o registro.
- Teste novo: toda função que usa o papel dos leitores tem o grupo de log dela na declaração `Log`, e a declaração
  não tem curinga. A função nova que entrar no papel sem a linha do log reprova na suíte.

## Sem tag, 14/12/2026 (branch leitor-lento-contratos-2026-12-14)

- Nasce o leitor lento dos contratos antigos (`carga_mapa/leitor_lento.py`, a função
  `carga-mapa-leitor-lento-contratos`, uma rodada por hora). Ele lê a lista de contratos do Portal de 01/01/2022 até a
  véspera da janela de 365 dias do leitor de 15 minutos, um dia por vez, do mais velho para o mais novo, com até 20
  páginas de 500 contratos por rodada e 5 segundos de pausa entre um pedido e o seguinte. O ponto de parada (o dia e
  a página) fica no S3, em `estado/pncp_leitor_lento_contratos.json`. A gravação usa o mesmo caminho da leitura de
  todo dia: o arquivo bruto, a tabela `publicacao` com a etapa contrato e o registro de leitura da lista `contrato`.
- O leitor lento para na primeira recusa do Portal (HTTP 403, HTTP 429 ou página no lugar do JSON), sem nova
  tentativa, e a rodada seguinte continua do dia e da página em que esta parou. A pausa dobra a cada recusa (de 5 até
  60 segundos, sem cair sozinha), e da segunda recusa seguida em diante ele pula rodadas (1, 3, 7, 15 e no máximo
  23). A queda de rede e o erro 5xx param a rodada sem contar como recusa.
- Os leitores do Portal passam a dizer quando estão pedindo (`carga_mapa/vez.py`). O leitor de 15 minutos e o de
  hora em hora gravam no S3, em `estado/portal_em_uso/`, a hora em que a rodada começou, a hora em que terminou e o
  intervalo do relógio (variável nova `CARGA_INTERVALO_S`). O que eles leem do Portal não mudou. O leitor lento
  confere esses arquivos antes de cada pedido e só pede com os dois parados e a mais de 90 segundos da rodada
  seguinte de cada um. Ele também pergunta ao banco se a leitura diária das assinaturas (`carga_pncp_assinatura`)
  está rodando, e fica parado das 6 às 12 horas de Brasília, que é a faixa da varredura diária, da reserva e da
  conferência de prorrogação.
- A dúvida da classificação do contrato publicado antes de 10/12/2025 não entra mais na fila do modelo forte, nem na
  leitura direta nem no envio em lote (`O_MODELO_FORTE_LE`, em `contato/classificacao_do_contrato.py`). O filtro de
  palavras e o modelo barato continuam lendo esses contratos, dentro do teto diário que já existe, e a dúvida fica
  aberta na aba dos órgãos com potencial. A leitura dos últimos 12 meses não mudou. A contagem das dúvidas ganhou o
  campo `antigas_fora_do_modelo_forte`, para a fila não parecer parada.
- Chaves novas no Terraform: `leitor_lento_contratos_ligado` (ligada), `paginas_leitor_lento_contratos` (20),
  `horario_leitor_lento_contratos` (uma rodada por hora) e `horas_paradas_leitor_lento_contratos` (das 6 às 12).
  Quando o período termina o leitor grava `terminou_em` e não pede mais nada. Nenhuma migração entrou, e nada foi
  publicado nem pedido ao Portal por este ramo.
## Sem tag, 14/12/2026 (branch receita-le-cnpj-do-cadastro-2026-12-14)

- A carga mensal da Receita lê o CNPJ de cada prefeitura no cadastro, na tabela `orgao` (linhas com o tipo
  `prefeitura`), pela função nova `receita.prefeituras_do_cadastro` (`contato/fontes/receita.py`). Até aqui o
  `_carregar_receita` de `contato/jobs/carga_fontes.py` lia esse CNPJ do arquivo do Siconfi, baixado junto com o IBGE
  a cada carga. Na conferência de 14/12/2026, pela leitura do banco da nuvem, o arquivo do Siconfi de 13/12/2026 tinha
  5.570 municípios com CNPJ, a `orgao` tinha 5.570 prefeituras, uma por cidade, e os pares de código do IBGE e CNPJ
  eram os mesmos nas 27 UFs. A única cidade sem prefeitura é Fernando de Noronha, que é distrito estadual.
- A carga da Receita para com o motivo escrito, em vez de classificar errado, em três casos: a UF sem cidade na tabela
  `municipio`, a cidade sem prefeitura no cadastro e a cidade com mais de uma prefeitura no cadastro. O erro traz o
  código e o nome de até 5 cidades.
- O download do IBGE e do Siconfi foi apagado: o módulo `contato/fontes/ibge.py` (o download da API de localidades, da
  DTB do geoftp e do Siconfi, a leitura dos arquivos e a gravação da tabela `municipio`), a fonte `ibge` do
  `contato.jobs.carga_fontes` e do `carga_mapa.fontes`, o código 75 de fonte fora, o campo `ibge_fora` do resumo da
  varredura, a variável `CONTATO_IBGE_ORIGEM` da tarefa do Fargate e o `tests/test_fontes_ibge.py`. A carga da Receita
  na nuvem deixa de rodar 27 downloads do IBGE antes do filtro. O comando padrão da tarefa do Fargate, que era a fonte
  `ibge`, passa a ser a ajuda do `carga_mapa.fontes`, porque toda execução já passa o comando dela.
- A tabela `municipio`, as migrações e tudo o que lê a tabela ficaram como estavam. O `sapl coletar` lê os nomes dos
  municípios só na tabela `municipio`, e o `sapl.nomes_dos_municipios` deixou de receber a pasta de dados.
- A atualização da tabela `municipio` e do CNPJ das prefeituras fica sem programa: cidade nova, mudança de nome,
  população nova e troca de CNPJ entram por mudança feita no banco, e um banco novo e vazio não tem comando que encha
  a tabela `municipio`. O item 30 da lista 2 do `O_QUE_EXISTE.md` registra essa falta.
- Os testes que montavam o banco pela carga do IBGE gravam as cidades e as prefeituras direto nas tabelas, pelo
  `tests/cadastro_apoio.py`.


## Sem tag, 14/12/2026 (branch prova-do-lote-2026-12-14)

- O lote de prova da segunda leitura em lote: o evento à mão `{"op": "prova_do_lote"}` da função
  `carga-mapa-leitura-do-modelo` envia, pelo envio de todo dia (o Fable 5.2, o critério em cache e a reserva de custo
  no `relogio_no_dia`), 5 dúvidas que o modelo forte já leu. A rodada seguinte do relógio colhe o lote e, por ele ser
  de prova, não chama a função do banco: nada é gravado, a classificação que vale não muda e nada novo vai para a
  planilha nem para o e-mail. O resultado fica em `modelo/entrada/leitura-diaria/prova_do_lote/` no bucket, e o
  resumo do envio e o da colheita dizem `"prova": true`. Serve para conferir na nuvem um envio e uma colheita de
  verdade com a fila vazia. Testes sem rede em `tests/test_segunda_em_lote.py`.

## Sem tag, 14/12/2026 (branch orgaos-com-potencial-na-planilha)

- Os órgãos com potencial de compra passam a sair todo dia na aba "Órgãos com potencial" da planilha do Google das
  dúvidas, uma linha por órgão, com os sistemas que ele ainda não tem e o que nele está vencido, vence em até 120
  dias ou está em dúvida (`carga_mapa/orgaos_com_potencial.py`, de carona na função da conferência de prorrogação,
  às 08:45). O órgão sem contrato nenhum entra com todos os produtos vendidos ao tipo dele.
- A aba sai inteira, com todos os órgãos (decisão do Ramon de 14/12/2026: "3- aba inteira"), e as linhas vêm em
  quatro grupos: primeiro o órgão com algum sistema de contrato vencido, depois o que tem contrato que vence em até
  120 dias, depois o que tem dúvida, e por último o órgão sem contrato conhecido. Dentro de cada grupo a ordem é
  alfabética, por estado, município e órgão. O corte continua como parâmetro desligado.
- A regra de quem ainda não tem o produto ganhou nome e mora num lugar só: a constante
  `SITUACOES_EM_QUE_O_ORGAO_JA_TEM` de `contato/situacao.py`. A consulta da situação devolve o campo novo
  `ainda_nao_tem` em cada linha, e a operação nova `situacao_do_orgao.orgaos_com_potencial` da função do banco usa
  a mesma função, em páginas pelo CNPJ. A operação só lê.
- A aba é só de leitura para a pessoa: o programa nunca lê os valores dela, e a rodada seguinte reescreve tudo. A
  falha ao escrever a aba não derruba as dúvidas nem as conferências, entra no resumo (`orgaos_com_potencial.erro`)
  e sobe no fim como `AbaDosOrgaosNaoEscrita`, para o alarme da função.
- Chaves novas no Terraform: `orgaos_com_potencial_ligados` (ligada) e `orgaos_so_com_contrato_ou_compra` (o corte
  que deixa só o órgão com contrato vencido, que vence, compra aberta ou dúvida, desligado). O evento
  `{"op": "orgaos"}` roda só a aba. Nada foi publicado nem escrito na planilha de verdade por este ramo.

## Sem tag, 14/12/2026 (branch carga-nada-some-calado-2026-12-14)

- O leitor das assinaturas dos editais do Portal (`contato/fontes/pncp_assinatura.py`) para de pedir na primeira recusa
  do Portal, sem nova tentativa. A recusa é o HTTP 403, o HTTP 429 ou a página HTML no lugar do JSON, a mesma lista do
  `carga_mapa/prorrogacao.py`. Na execução de 14/12/2026 a consulta das compras recebeu HTTP 429 (Too Many Requests)
  desde o primeiro minuto (a primeira janela perdida saiu no registro com 41 s de rodada), o leitor tentou 3 vezes
  cada pedido recusado, partiu cada janela recusada em pedidos menores, e o resumo fechou com 245 erros, 75 pedidos
  perdidos e 32 janelas de 1 dia perdidas (29 delas do pregão eletrônico), dizendo `janelas_para_a_proxima` 0.
- Nenhuma janela da consulta some calada. A que cai em todas as tentativas, a que o Portal recusa e a que o teto de
  tempo não deixa pedir ficam gravadas na linha `pncp_assinatura.consulta` da tabela
  `identidade_do_banco_e_ponto_de_parada_de_cada_fonte`, e a rodada seguinte pede primeiro as janelas que cobrem esses
  dias, de todas as modalidades. O resumo ganhou `portal_recusou`, `recusas`, `portal_pediu_espera` (o cabeçalho
  Retry-After, quando vem), `janelas_pendentes_da_rodada_anterior`, `janelas_pendentes_fora_do_periodo`,
  `pausa_da_consulta_s` e `pausa_da_proxima_consulta_s`, e o `janelas_para_a_proxima` passou a contar também a janela
  perdida. O `parou_no_teto` fica só para o teto de tempo.
- A pausa entre dois pedidos da consulta das compras subiu de 0,3 s para 1 s, e a rodada que recebe recusa na consulta
  dobra a pausa da rodada seguinte, até 8 s. A pausa não volta a cair sozinha. Depois de uma recusa a rodada não pede
  mais nada ao Portal: as prefeituras com compra já lida são contadas em `prefeituras_para_a_proxima`, e a prefeitura
  cujo edital foi recusado vai para o fim da fila com o motivo `recusa`.
- A tarefa `ibge` saiu do fluxo diário (`carga_mapa/fluxos/carga_diaria.yaml.tftpl`), e as 7 tarefas do SAPL deixaram
  de baixar o IBGE dentro do contêiner delas (`carga_mapa/fontes.py`): o `sapl coletar` lê os nomes dos municípios na
  tabela `municipio` do banco, que continua valendo. Nenhuma tarefa do fluxo diário pede nada ao IBGE. Em 14/12/2026 o
  servidor do IBGE ficou fora e a execução do dia terminou FAILED só por essa tarefa. O resumo da varredura perdeu o
  campo `avisos`, que só existia para o IBGE dentro do SAPL.
- O código do download do IBGE (`contato/fontes/ibge.py`) e a fonte `ibge` da varredura continuam no repositório,
  porque a carga mensal da Receita depende deles: o `_carregar_receita` de `contato/jobs/carga_fontes.py` lê do arquivo
  do Siconfi, baixado no mesmo contêiner, o CNPJ de cada prefeitura, que a tabela `municipio` não guarda.

## Sem tag, 14/12/2026 (branch porteiro-so-formato-do-banco-2026-12-14)

- O porteiro da publicação (`scripts/porteiro_leitores.py`) só espera na PR que muda o formato do banco, por decisão do
  Ramon de 14/12/2026 ("trava só quando muda o formato do banco"). O formato do banco é versionado pelas migrações de
  `contato/migrations`, então a PR que toca um arquivo dessa pasta (a migração de volta inclusive) espera a janela dos
  leitores como antes, e a que não toca segue direto para o merge, sem ler relógio, registro nem outra publicação. Nos
  quatro deploys de 14/12/2026 o porteiro esperou 158, 613, 67 e 297 s, e nenhuma das quatro PRs trazia migração.
- Na dúvida o porteiro espera como antes: lista de arquivos da PR ausente, vazia, com item sem caminho ou com 100
  arquivos ou mais (o `gh` corta a lista em 100).
- O `scripts/publica.py` escreve em uma linha qual caminho a PR tomou e por quê. A PR que segue direto faz o merge
  também sem perfil da AWS, porque o porteiro não lê nada nesse caminho, e a conferência na nuvem fica sem fazer.

## Sem tag, 14/12/2026 (branch leitura-diaria-em-lote)

- A segunda leitura das dúvidas na rodada do relógio (Claude Fable 5.2, função `carga-mapa-leitura-do-modelo`) saiu
  da chamada direta e foi para o lote da Anthropic, com o critério em cache (`carga_mapa/segunda_em_lote.py`). O
  relógio envia o lote numa rodada e colhe numa rodada seguinte. A fila, o teto de US$ 2,00 por dia contado no custo
  reservado, o contador `relogio_no_dia` e a gravação pela `classificacoes.gravar_do_modelo_forte` não mudaram.
- O pedido expirado ou com erro deixa a dúvida na fila, o envio sem resposta é procurado na lista dos lotes antes de
  outro envio, e o lote que não se deixa colher em 30 horas é deixado, com erro para o alarme. O resumo da rodada diz
  lotes enviados, colhidos, pendentes e abandonados.
- A chamada à mão `{"op": "segunda_leitura"}` continua direta e não lê o par que está num lote pendente.
- O lote mínimo (palavras do Ramon, 14/12/2026: "Cinco, pode segurar a dúvida para se juntar às outras."). A rodada
  do relógio só envia o lote quando a fila tem pelo menos 5 dúvidas (`LOTE_MINIMO`), o menor número em que o custo
  esperado de cada dúvida cabe no teto de 5 centavos de real: US$ 0,009051 (4,89 centavos) com 5 e US$ 0,009460
  (5,11 centavos) com 4. O teto (`TETO_POR_DUVIDA_EM_CENTAVOS_DE_REAL`), o câmbio (`REAIS_POR_DOLAR`, R$ 5,40 por
  dólar, suposição da sessão) e os tokens da conta são constantes do `carga_mapa/segunda_em_lote.py`. Com menos de
  5 dúvidas elas ficam na fila, sem prazo e sem erro, e o resumo diz `duvidas_esperando_juntar`. A colheita do lote
  pendente e a chamada à mão não mudaram.
- A imagem das funções da carga leva o módulo novo (linha COPY do alvo `laco` do `carga_mapa/Dockerfile`).
- Testes sem rede em `tests/test_segunda_em_lote.py`. Os testes da rodada do relógio que estavam em
  `tests/test_segunda_leitura.py` foram reescritos lá, para o lote.

## Sem tag, 14/12/2026 (branch imagem-leva-o-ensaio-2026-12-14)

- A imagem das funções Lambda da carga passou a levar o `carga_mapa/ensaio_em_lote.py` (linha COPY do alvo `laco`
  do `carga_mapa/Dockerfile`). Na publicação da PR 121 o arquivo ficou fora da lista, e o pedido
  `{"op": "ensaio_em_lote", "pedido": "enviar"}` caiu na nuvem com `cannot import name 'ensaio_em_lote' from
  'carga_mapa'`. Nenhum lote foi criado e nada foi gasto.
- O `tests/test_imagem_do_laco.py` lê o código das funções que o Terraform aponta para a imagem, segue os imports
  de `carga_mapa` (também o import escrito dentro de função) e reprova o arquivo que a linha COPY não leva.

## Sem tag, 14/12/2026 (branch ensaio-opus-lote)

- A função da leitura pelo modelo ganhou o ensaio em lote, uma operação à parte que não muda a leitura de todo dia
  (`carga_mapa/ensaio_em_lote.py`). O pedido `{"op": "ensaio_em_lote", "pedido": "enviar"}` manda ao lote da
  Anthropic até 100 dúvidas que o Claude Fable 5.2 já respondeu, para o Claude Opus 5.5 reler com o critério em
  cache, e o pedido `{"op": "ensaio_em_lote", "pedido": "colher"}` grava o resultado num arquivo do bucket. Nada é
  gravado no banco, e o custo máximo somado dos lotes de um dia para em US$ 1,50, numa constante do código.
- A função do banco ganhou a operação de leitura `classificacoes.lidas_pelo_modelo_forte`, a amostra do ensaio: os
  pares que o modelo forte já leu, na proporção real entre os resolvidos e os que continuam em dúvida.

## Sem tag, 14/12/2026 (branch ibge-nao-trava-2026-12-14)

- O download do IBGE desiste em menos de 1 minuto quando o servidor não abre conexão: 2 tentativas, com 20 s de espera
  no geoftp (a DTB) e 60 s no Siconfi, e o comando sai com o código 75 (`contato/fontes/ibge.py`, `FonteFora`). Antes só
  a resposta HTTP de erro era tratada. Em 14/12/2026 o geoftp ficou sem conexão, cada uma das 27 UFs esperou os 130 s
  do sistema operacional, e a tarefa `ibge` foi derrubada duas vezes no teto de 1 hora do Airflow sem servidor.
- A varredura (`carga_mapa/fontes.py`) lê o código 75 e pula o download do IBGE das outras UFs, em vez de repetir a
  espera 27 vezes. Na fonte `ibge` a carga também é pulada e a tarefa termina com código 1, que dispara o aviso do
  contêiner. O resumo ganhou os campos `avisos` e `ibge_fora`.
- As 7 tarefas do SAPL deixaram de depender da tarefa `ibge` no fluxo diário (`carga_mapa/fluxos/carga_diaria.yaml.tftpl`).
  Com a dependência, a falha do IBGE deixava sem rodar o SAPL, o diário da AMM, o leitor das assinaturas do PNCP e o
  dbt. O serviço ignora `trigger_rule`, então a dependência saiu.
- O `sapl coletar` lê os nomes dos municípios na tabela `municipio` do banco quando o IBGE do dia não está na pasta, numa
  conexão só de leitura (`sapl.nomes_dos_municipios`). No contêiner do SAPL o download do IBGE que falha vira aviso no
  resumo, sem derrubar a tarefa. Na Receita a falha continua falha, porque a carga dela usa o CNPJ da prefeitura que
  vem do Siconfi do dia.
- O runbook ganhou a seção "Rodar o fluxo diário de novo, à mão".
- O leitor das assinaturas dos editais do Portal (`carga_pncp_assinatura`) ganhou teto de 50 minutos por rodada
  (`--teto-minutos`, `pncp_assinatura.TETO_DA_RODADA_S`). A consulta das compras para de pedir aos 35 minutos e a
  leitura das prefeituras aos 50, o job fecha com sucesso e o resumo diz o que ficou para a rodada seguinte
  (`parou_no_teto`, `janelas_para_a_proxima`, `prefeituras_para_a_proxima`). Em 13/12/2026 a tarefa foi derrubada
  duas vezes pelo teto de 1 hora do Airflow sem servidor, sem fechar. A prefeitura já gravada não é baixada de novo.
- A consulta das compras tenta cada pedido 3 vezes em vez de 6, com os mesmos 60 s por tentativa
  (`TENTATIVAS_DA_CONSULTA`). Os pedidos do edital continuam com 6. A janela sem resposta custava de 7 a 14 minutos.
- O `tests/test_carga_mapa.py` ganhou uma guarda: o executor padrão do `fontes.rodar` é trocado em todo teste do
  arquivo, e o teste que esquecer o executor falso para em vez de subir comando de verdade.

## Sem tag, 14/12/2026 (branch volta-pela-planilha-2026-12-14)

- A pessoa passa a responder as dúvidas da classificação numa planilha do Google, no lugar do arquivo `.jsonl` no
  bucket, que continua aceito. A rodada das 08:45 lê as linhas preenchidas da aba "Dúvidas abertas", grava cada uma
  pela mesma operação da volta por arquivo, passa as gravadas para a aba "Respondidas" e regrava a aba das abertas só
  com o que continua aberto (`carga_mapa/planilha_das_duvidas.py`, só com a biblioteca padrão).
- A chave da conta de serviço do Google vem do parâmetro cifrado `/contato/venda/google_planilhas_conta_de_servico`,
  lido em tempo de execução. Sem o parâmetro, ou com a planilha sem responder, a rodada não falha e avisa no resumo.
- O e-mail das dúvidas ficou curto: quantas dúvidas esperam, o link da planilha e como responder. Ele só sai quando a
  aba foi regravada na rodada.
- A função da conferência de prorrogação aceita o evento `{"op": "duvidas"}`, que roda só as dúvidas, sem pedido ao
  Portal.

## Sem tag, 14/12/2026 (branch contador-do-relogio-2026-12-14)

- A segunda leitura (Claude Fable 5.2) passou a ter dois gastos do dia no arquivo de estado dela. O relógio soma em
  `relogio_no_dia`, contra o teto de US$ 2,00, e a passada à mão com teto próprio soma em `direto_no_dia`, contra o
  teto dela. Em 14/12/2026 a passada à mão com teto de US$ 45,00 somou US$ 24,07 no gasto único do dia, e o relógio
  das 08:05 leu 0 pares. O gasto máximo de um dia é US$ 2,00 do relógio mais o teto próprio da passada à mão.

## Sem tag, 13/12/2026 (branch conserto-cartao-1-2026-12-13)

- O alarme da leitura pelo modelo e o da conferência de prorrogação passaram a olhar 1 hora em vez de 24. Com a janela
  de 24 horas o alarme ficava ligado o dia inteiro depois de um erro, e o erro seguinte não mandava e-mail.
- Quatro funções que não tinham alarme ganharam um, sobre os erros da função: `carga-mapa-lote-modelo`,
  `carga-mapa-migracao`, `contato-venda-banco` e `contato-venda-porta` (`carga_mapa/terraform/alerta.tf`). A pasta
  passa a ter 14 alarmes, 4 acima dos 10 da faixa gratuita do CloudWatch, a US$ 0,10 cada por mês.
- A leitura pelo modelo deixou de terminar sem erro quando não leu nada: a rodada do relógio que para no teto do lote,
  os pares que esperam mais de 3 dias para juntar o mínimo do lote, o trabalho que passa de 36 horas e o trabalho que
  morre viram erro da função, e o alarme avisa.
- O pedido ao modelo diz que o texto do contrato é dado e não ordem, e fecha esse texto entre `<contrato>` e
  `</contrato>`. O texto do critério e a versão dele não mudaram, então nenhum par é lido de novo.
- A leitura ganhou o ensaio (`{"op": "ensaio", "rota": "anthropic", "modo": "direto", "pares": 100}`): relê até 100
  pares que já têm resposta, não grava nada na tabela e devolve a comparação com o banco, os tokens e o custo. A
  função do banco ganhou a operação de leitura `classificacoes.com_resposta`.
- As dúvidas da classificação passam pelo Claude Fable 5.2 antes de chegar à pessoa (a segunda leitura,
  `{"op": "segunda_leitura"}`): um par por chamada pela rota da Anthropic, uma vez por versão do critério, com teto de
  US$ 2,00 por dia e teto próprio de até US$ 45,00 na chamada à mão. O que ele decide entra no banco com o nome dele,
  e só o que ele também devolve como dúvida vai para a pessoa. A função do banco ganhou as operações
  `classificacoes.duvidas_para_o_modelo_forte` e `classificacoes.gravar_do_modelo_forte`, e o papel da função da
  leitura ganhou a permissão de ler o parâmetro da chave da Anthropic.
- As dúvidas chegam à pessoa por e-mail: com dúvida aberta, a rodada das 08:45 publica a lista e o passo a passo num
  tópico próprio do SNS (`carga_mapa/terraform/duvidas.tf`). O endereço vem do segredo `EMAIL_DAS_DUVIDAS` do
  repositório, e sem ele vale o endereço dos alarmes. O e-mail que não sai vira erro da função.
- O arquivo de respostas com mais de 500 linhas é gravado inteiro: o recibo guarda até onde a gravação chegou, e a
  rodada seguinte continua dali. O id repetido no arquivo é recusado antes do primeiro pedido.
- A dúvida que a pessoa devolve como dúvida sai do arquivo diário e não volta todo dia. O órgão continua sinalizado.
- A rodada das dúvidas termina com erro quando há dúvida aberta e a pasta do dia fica sem arquivo.
- O passo a passo da pessoa (pegar as dúvidas e devolver as respostas) entrou em `docs/runbook.md`, com um teste de
  ponta a ponta sobre um S3 simulado.
- Os textos que ainda diziam 05:15 para a conferência de prorrogação dizem 08:45, o horário que vale desde 13/12/2026.

## Sem tag, 13/12/2026 (branch leitura-direta-2026-12-13)

- A leitura diária pelo modelo ganhou o modo direto, desligado por padrão (`CARGA_LEITURA_MODO`, variável
  `leitura_do_modelo_modo`, que nasce em `lote`): um par por chamada ao modelo, sem esperar juntar 100, com o mesmo
  texto do critério, o mesmo texto por par e a mesma gravação (`classificacoes.gravar_do_modelo`) do lote. A pausa
  entre chamadas e o limite de chamadas por minuto são variáveis, e a rodada para antes de a função acabar.
- O modo direto tem duas rotas (`carga_mapa/rota_do_modelo.py`, variável `leitura_do_modelo_rota`, que nasce em
  `amazon`): o InvokeModel do Bedrock com o Claude Haiku 4.5 (US$ 1,10 e US$ 5,50 por milhão de tokens) e a Messages
  API da Anthropic com o Claude Haiku 5.5 (US$ 0,10 e US$ 0,50 por milhão), com a chave lida de um parâmetro cifrado
  do Parameter Store. O teto em dólares do código vale para as duas, com o preço de cada uma, e na rodada do relógio
  ele soma o dia inteiro.
- O papel da função não ganhou permissão nova. As duas regras que faltam (chamar o modelo e ler o parâmetro da
  chave) estão descritas no `O_QUE_EXISTE.md` e entram por decisão do Ramon.

## Sem tag, 13/12/2026 (branch leva-grande-2026-12-13)

- A carga das respostas dos agentes passa a ler um segundo arquivo do pacote, opcional:
  `contato/dados/classificacao_da_leva_grande_2026-12-13.jsonl`, com os pares que a fila da leitura ainda devolvia sem
  resposta, lidos por agentes na assinatura com o mesmo roteiro, o critério `2026-12-13` e a origem `passada_grande`.
  A operação `carregar_classificacao` roda `carregar_respostas_dos_agentes`
  (`contato/classificacao_do_contrato.py`): confere todos os arquivos presentes antes da primeira gravação, pula o
  opcional que não está no pacote e nunca regrava linha, então a resposta da pessoa (`pessoa_com_modelo_forte`) fica
  como está. A resposta da operação ganha `arquivos` e `arquivos_ausentes`.
- O `analises/classificacao_passada_grande_2026-12-13/monta_carga.py` ganha a opção `--leva <pasta saida>`, com
  `--entrada <pasta entrada>` para conferir os ids e `--parcial` para aceitar par sem resposta. O arquivo da leva não
  entra neste pacote.

## Sem tag, 13/12/2026 (branch leitura-diaria-modelo-da-nuvem)

- A leitura diária dos contratos suspeitos pelo modelo da nuvem: a função `carga-mapa-leitura-do-modelo`
  (`carga_mapa/leitura_do_modelo.py`, `carga_mapa/terraform/leitura_do_modelo.tf`) lê na função do banco os pares sem
  resposta com a versão vigente do critério, monta o lote do Bedrock, grava o custo máximo do volume no log, para no
  teto de US$ 2,00 que já existe em `carga_mapa/lote_modelo.py`, e grava as respostas com a origem `modelo_da_nuvem`.
  Ela nasce desligada (`leitura_do_modelo_ligada = false`), com um teste de 100 contratos chamado à mão.
- A função do banco ganha as operações `classificacoes.sem_resposta` e `classificacoes.gravar_do_modelo`. A resposta que
  o modelo não decide entra como dúvida, e o par que já tem resposta com a mesma versão do critério nunca é regravado.
  O par com resposta de pessoa com modelo forte nunca é lido de novo nem regravado, nem com versão nova do critério.
- O modelo lê também a compra em andamento (`LE_A_COMPRA_EM_ANDAMENTO`, em `contato/criterio_da_classificacao.py`), e
  a compra lida recebe na consulta da situação o tratamento do contrato com a mesma resposta: com dúvida, continua
  valendo como "comprando agora" e sai sinalizada como dúvida com a origem `leitura_em_duvida`, como módulo ou
  serviço de pessoas vira critério de prioridade baixa, e como fora sai da linha.
- A chamada à mão da leitura diária aceita um teto próprio só para aquela rodada
  (`{"op": "roda", "teto_desta_rodada_em_dolares": 4.5}`), até o limite duro novo de US$ 5,00
  (`LIMITE_DURO_EM_DOLARES`, em `carga_mapa/lote_modelo.py`). O teto do código continua em US$ 2,00 e é o único que a
  rotina agendada usa. O log grava o teto que valeu e de onde ele veio, e duas chamadas à mão dentro de 300 segundos
  não pedem dois lotes.

## Sem tag, 13/12/2026 (branch duvidas-para-pessoa-com-modelo-forte)

- O contrato que o modelo deixou em dúvida sai todo dia em lotes no bucket da carga
  (`estado/duvidas_da_classificacao/abertas/`), no formato que a pessoa já usou, com a versão e o texto do critério
  (operação `classificacoes.duvidas_abertas` da função do banco e `carga_mapa/duvidas.py`).
- A resposta da pessoa, posta em `estado/duvidas_da_classificacao/respostas/`, entra na tabela
  `classificacao_do_contrato_potencial` com a origem `pessoa_com_modelo_forte` e a versão do critério (operação
  `classificacoes.resolver_duvidas`). A linha anterior fica no recibo do arquivo, e o arquivo com recibo não é lido
  de novo.
- A rodada anda de carona na função da conferência de prorrogação, às 05:15, com a chave
  `duvidas_da_classificacao_ligadas`, e a função passou a receber o nome do bucket.

## Sem tag, 13/12/2026 (branch classificacao-termos-criterio-carga)

- O texto do critério da classificação do contrato passa a morar no código publicado
  (`contato/criterio_da_classificacao.py`), com a versão `2026-12-13`, e cada resposta gravada guarda a versão e a
  origem (migração 0022, colunas `versao_do_criterio` e `origem` de `classificacao_do_contrato_potencial`).
- A carga da leitura grande dos agentes de 12/12/2026 (7.609 respostas, 72 em dúvida) vai no pacote e entra na tabela
  pela operação `carregar_classificacao` da função da migração, chamada pelo workflow da publicação. A linha que já
  existe fica como está. O programa `scripts/carrega_classificacao_dos_contratos.py`, que enviava a carga do Mac, saiu.
- O catálogo ganhou os 8 termos largos da leitura grande que faltavam, e 9 termos perderam a palavra acompanhante ou a
  palavra que exclui. Os 10 termos da leitura grande com `nao_entra` voltaram a valer no mesmo dia, num commit só deles
  (decisão do Ramon de 13/12/2026: "Nada a ver. Pode manter."): eles acham o contrato e a resposta do modelo decide.
- A publicação refaz sozinha a busca dos termos nas publicações já gravadas quando o catálogo muda: o trabalho
  `busca_dos_termos` do workflow chama a operação `refazer_busca_dos_termos` da função da migração depois da carga
  das respostas, uma chamada por vez, e o ponto de parada fica no banco (`contato/marca.py`,
  `scripts/aws/refaz_busca_dos_termos.py`).
- A busca refeita ganhou o caminho curto: a função guarda o retrato do catálogo buscado, descobre quais termos
  entraram, saíram ou mudaram, e refaz a busca só nas publicações cujo objeto traz uma grafia desses termos. Para os
  termos desta mudança a varredura mediu 134 segundos de banco e achou 8.311 publicações, contra cerca de duas horas
  da base inteira, que fica como reserva para o banco sem retrato confiável.
- A primeira busca não passa mais a base inteira: o pacote leva o retrato inicial do catálogo
  (`contato/dados/retrato_inicial_do_catalogo.json`, versão `2026-12-13`), que é o catálogo da linha principal, e a
  função parte dele quando o banco é o que foi conferido. A conferência, só com leitura, refez em memória a busca da
  base inteira da nuvem: 5 publicações entre 2.232.128 diferiam, todas sem um achado de termo da PR 97, e o catálogo
  de antes da PR 97 entra no arquivo como catálogo anterior para a primeira busca consertar as 5.

## Sem tag, 12/12/2026 (branch bedrock-lote-modelo)

- O lote do modelo de linguagem entra no Terraform (`carga_mapa/terraform/lote_modelo.tf`): o papel
  `carga-mapa-lote-modelo-bedrock`, que o Bedrock assume para ler `modelo/entrada/`, gravar `modelo/saida/` e chamar o
  Claude Haiku 4.5 pelo perfil us., e a função `carga-mapa-lote-modelo`, fora da VPC e na imagem do laço, que pede o
  trabalho em lote. A passada mensal vai pelo lote porque a cota sob demanda da conta é 0.
- A função (`carga_mapa/lote_modelo.py`) confere o formato, as linhas (de 100 a 100.000) e o custo máximo contra o teto
  de US$ 2 antes do pedido, aos preços do lote da lista de preços da AWS de 12/12/2026 (US$ 0,55 e US$ 2,75 por milhão
  de tokens de entrada e de saída).
- O teto dos serviços ganha `bedrock:CreateModelInvocationJob` e `bedrock:StopModelInvocationJob`. A mesma mudança
  está na PR 103, igual, e a subida espera o comando único do administrador daquela PR (seção "O comando do
  administrador para as duas permissões" do `infra/github/README.md`), antes da publicação das duas.

## Sem tag, 13/12/2026 (branch publicacao-mais-rapida)

- O trabalho da publicação (`.github/workflows/publica.yml`) roda numa máquina arm64 do GitHub, e a imagem das fontes é
  montada sem emulação. Na rodada de medição 49138132605 a montagem levou 50 s. Com emulação ela levou de 270 a 452 s
  nas 8 publicações verdes de 12/12/2026 que montaram a imagem.
- O `scripts/publica.py` ganha o porteiro (`scripts/porteiro_leitores.py`) entre a CI verde e o merge. Ele lê os
  relógios ligados da carga e o registro de cada leitor, e só espera quando há rodada em andamento, rodada prevista
  para o trecho da troca do código ou outra publicação rodando. A regra seguida à mão (publicar no minuto seguinte a
  uma rodada do leitor) fazia esperar até 15 minutos. Sem perfil da AWS o merge não sai, e o `--sem-porteiro` volta ao
  comportamento anterior.
- O `scripts/publica.py` consulta a rodada de publicação de 5 em 5 s (eram 20) e escreve quantos segundos se passaram
  do comando até o código novo no ar, com a parte da CI e a do porteiro.

## Sem tag, 13/12/2026 (branch banco-teto-conexoes-e-alarme-memoria)

- A carga feita à mão roda um lote por vez: os quatro programas de ondas de `analises/` só aceitam 1 na opção de
  paralelismo (nasciam em 6, 5 e 3) e cada chamada à função espera a vez na trava de arquivo de
  `contato/um_lote_por_vez.py`, que vale também entre dois programas no mesmo Mac. Em 12/12/2026 oito cadeias ao mesmo
  tempo levaram o banco a 16 conexões, 58 MB livres e ao reinício das 14:56.
- O usuário `contato_lambda` (o da função do banco, do contêiner das cargas e do dbt) ganha teto de 10 conexões no
  próprio banco, posto pela operação `migrar` da função da migração (`carga_mapa/permissoes.py`, `TETO_DE_CONEXOES`).
  A rotina agendada usou até 4 conexões de 29/11 a 13/12/2026. O teto só vale depois da publicação.
- O banco ganha o quarto alarme, `carga-mapa-banco-memoria-baixa`: memória livre abaixo de 50 MB por 10 minutos
  (`carga_mapa/terraform/banco_alarmes.tf`). Os três que existiam olham CPU, conexões e crédito de CPU.

## Sem tag, 12/12/2026 (branch publicacao-cria-fluxo-airflow)

- A política `escrita` do papel `github-publica-captacao` ganha a regra `CriaFluxoDoAirflow`
  (`infra/github/main.tf`): `airflow-serverless:CreateWorkflow` e `airflow-serverless:TagResource` em `workflow/*`,
  porque o serviço confere a criação antes de o fluxo ter nome. A `FluxosDoAirflow` fica só com a atualização nos
  fluxos `carga-mapa-*`. As outras ações da criação, lidas no esquema do recurso, já estavam nas políticas
  (`infra/github/README.md`, seção "O papel da publicação cria fluxo do Airflow"). Depois do apply e do merge, ligar
  `fluxo_tce_mg_ligado` cria o fluxo do dia 20.
- O teto dos serviços (`infra/github/tetos/servicos.json.tftpl`) ganha `bedrock:CreateModelInvocationJob` e
  `bedrock:StopModelInvocationJob`, igual à PR 101 do lote do modelo de linguagem, para as duas permissões do dia saírem
  num comando só do administrador, antes do merge (seção "O comando do administrador para as duas permissões").

## Sem tag, 13/12/2026 (branch prorrogacao-segunda-tentativa)

- A conferência de prorrogação e a das compras abertas (`carga_mapa/prorrogacao.py`) dão uma segunda tentativa, e só
  uma, 6 s depois, ao pedido que cai por rede ou por erro do Portal (5xx). A recusa (403, 429 ou resposta 200 que não é
  JSON) não ganha segunda tentativa e para a rodada. A linha de log da rodada traz em `falhas` a chave de cada contrato
  sem resposta, o pedido que falhou, o código da última resposta e as tentativas, mais `segundas_tentativas` e
  `recusa_do_portal`. A rodada de 12/12/2026 deixou 18 contratos sem resposta e a de 13/12/2026 conferiu 0 de 60, com o
  Portal fora de madrugada, e o log só trazia a contagem. A margem de tempo da função passou de 90 s para 165 s, porque
  o contrato com duas tentativas em cada pedido leva até 135 s.
- O relógio da conferência de prorrogação saiu das 05:15 para as 08:45 de Brasília (`horario_conferencia_prorrogacao`,
  em `carga_mapa/terraform/variables.tf`), porque em 13/12/2026 o leitor de 15 minutos ficou sem conexão com o Portal
  das 04:39 às 07:54. O horário novo só vale depois da publicação. Às 08:45 a rodada cruza com a chamada das 08:40 da
  reserva nos dias em que a reserva ainda tem página a ler, sem disputar cursor com ela.

## Sem tag, 12/12/2026 (branch tce-mg-fluxo-atras-de-variavel)

- O fluxo `tcemg` do Airflow sem servidor só é criado com a variável `fluxo_tce_mg_ligado` em `true`
  (`carga_mapa/terraform/variables.tf`), e ela nasce em `false`. As publicações das PRs 98 e 100 pararam no
  `terraform apply` porque o papel `github-publica-captacao` não pode criar fluxo: o serviço confere o
  `airflow-serverless:CreateWorkflow` em `workflow/*`, e a política escrita só libera `workflow/carga-mapa-*`. O YAML do
  fluxo no S3 continua, porque já está no estado, e o relógio da comparação (`tce_mg.tf`) não muda. Depois que a
  permissão for aplicada, ligar a variável cria o fluxo do dia 20.

## Sem tag, 12/12/2026 (branch tce-mg-carga-relogio-agenda)

- O relógio da comparação dos contratos do Tribunal com o Portal entra no Terraform (`carga_mapa/terraform/tce_mg.tf`):
  o EventBridge Scheduler chama a função do banco a cada 2 minutos, com 200 linhas e sem cursor, pelo papel
  `carga-mapa-relogio`, que ganha a permissão de chamar a função do banco (`laco.tf`). A permissão espera o sim do
  Ramon antes da publicação.
- A agenda mensal da carga do Tribunal: o fluxo `tcemg` do Airflow sobe no dia 20 o job `contato.jobs.carga_tce_mg`,
  que lê do S3, pelo boto3, o download mais novo com manifesto e pula a data que o progresso já tem inteira.
- A chamada da comparação sem cursor e sem refazer lê a fila pelo índice da coluna do resultado, e o `comparar` da
  linha de comando passa a mandar cursor desde a primeira chamada. O teto de 10 segundos de cada consulta veio da
  PR 99, já publicada.
- Os quatro scripts de estudo da carga, da comparação e do recálculo de 12/12/2026 entram em `analises/`.

## Sem tag, 12/12/2026 (branch tce-mg-comparacao-teto)

- A comparação dos contratos do Tribunal de Contas de Minas com o Portal ganha teto no banco: statement_timeout
  de 10 s em cada comando e idle_in_transaction_session_timeout de 3 s na transação que grava. Das 14:47 às 15:01
  de 12/12 as chamadas cortadas pelos 15 s da função deixavam a leitura rodando no banco.
- Migração 0020: o índice parcial `idx_publicacao_contrato_do_portal_por_orgao_e_assinatura` (CNPJ e assinatura,
  só contrato do Portal), para a leitura dos candidatos aplicar a janela de datas dentro do índice em vez de ler
  toda publicação de cada órgão da fatia (1.042 publicações lidas para 0 candidatas na medição de 12/12).
- A linha de comando `python -m contato.tce_mg comparar` ganha `--limite`, `--pausa`, `--teto-da-fatia` e
  `--minuto-da-coleta`: uma fatia por vez, pausa nos 3 minutos de cada rodada da coleta e parada na fatia lenta ou
  no primeiro erro, sem nova tentativa. A saída é 1 quando parou antes da fila acabar.

## Sem tag, 12/12/2026 (branch termos-crm-repositorio-redacao)

- O catálogo `instancias/produtos.toml` ganha 15 termos de busca, decididos em 12/12/2026 a partir da oitava rodada da
  medição de termos: 6 no `crm` e 5 no `repositorio`, como produto, e 4 na `redacao_legislativa` como serviço feito
  por pessoas (evidência `servico_de_gente`, veredito `entra_com_condicao`). Todo produto do catálogo passa a ter
  termo, e o teste de `tests/test_marca.py` confere cada um dos 15 num objeto de contrato. Nada muda no código da
  busca, e o recálculo na nuvem ainda não rodou com os termos novos.

## Sem tag, 12/12/2026 (branch cidades-de-cada-consorcio)

- A migração `0016_cidades_que_compoem_cada_consorcio.sql` cria a tabela `cidades_que_compoem_cada_consorcio`, o passo 4
  do desenho de 11/12/2026: uma linha por consórcio e cidade que o compõe, com de onde a ligação veio
  (`contrato_de_rateio_no_tce_mg` ou `outro_contrato_no_tce_mg`), a data do contrato mais recente e a hora da leitura,
  com chave para `orgao` e para `municipio`. Ela nasce vazia, e o caminho de volta está em `contato/migrations/volta/`.
- O leitor `contato/fontes/tce_mg_consorcios.py` tira dos arquivos anuais de contratos do TCE-MG já baixados no Mac o
  par cidade e consórcio: o contrato cujo contratado é consórcio, pelo CNPJ das listas ou pelo nome, e o rateio vale
  mais. A função do banco ganha `consorcios.gravar_cidades`, `consorcios.cidades_de_um_consorcio`,
  `consorcios.de_uma_cidade` e `consorcios.contar_cidades_conhecidas` (`contato/cidades_do_consorcio.py`). Nada disso
  rodou na nuvem.
- A segunda fonte das cidades de cada consórcio é o Portal Nacional, pela tabela `publicacao`: a cidade que publicou
  contrato ou empenho com o consórcio como fornecedor compõe o consórcio, e rateio no objeto é o sinal mais forte. A
  migração `0018_cidades_do_consorcio_pelo_portal.sql` põe `contrato_de_rateio_no_portal` e `outro_contrato_no_portal` na
  lista fechada de `de_onde_veio` (a 0016 já estava aplicada na nuvem, por isso a lista muda numa migração nova, com o
  caminho de volta em `contato/migrations/volta/`), a função do banco ganha `consorcios.gravar_cidades_pelo_portal` (uma fatia de `publicada_em` por pedido), e o job novo
  `contato/jobs/carga_cidades_dos_consorcios.py` roda a operação em fatias de 15 dias sobre os últimos 12 meses como o
  último comando da varredura mensal da Receita (`carga_mapa/fontes.py`). O rateio de uma fonte vence o outro contrato
  da outra, e o rateio nunca é trocado por outro rateio. Nada disso rodou na nuvem.
- `cidades_que_compoem_cada_consorcio` entra na lista `ESCRITA` de `carga_mapa/permissoes.py`, que a operação `migrar`
  aplica em toda publicação: sem ela o usuário restrito da função do banco e da carga mensal não tinha SELECT, INSERT nem
  UPDATE na tabela (lido no banco da nuvem em 12/12/2026, só o dono e o papel da consulta livre), e as operações
  `consorcios.gravar_cidades` e `consorcios.gravar_cidades_pelo_portal` falhariam na primeira gravação.

## Sem tag, 12/12/2026 (branch filtro-receita-tipo-juridico)

- O filtro da Receita ganha a seleção pelo tipo jurídico (passo 0 de `contato/fontes/receita.py` e de
  `carga_mapa/receita_spark.py`): o CNPJ com registro de consórcio público (1210 e 1228), com registro de associação
  privada (3999) e nome de associação de municípios, ou com registro municipal (1031, 1120, 1155, 1180, 1279, 1309 e
  1333) e nome de água e esgoto, de previdência, de consórcio ou de associação de municípios, entra no alvo mesmo fora
  da atividade 8411-6/00. A agência reguladora intermunicipal com registro de consórcio entra como consórcio. O job
  do Glue recebe as listas em `--naturezas-municipais`, `--naturezas-consorcio` e `--naturezas-associacao`, e vazio
  desliga a seleção. Os arquivos filtrados continuam iguais byte a byte nos dois
  filtros, e o resumo de cada parte ganha a contagem `alvo_pelo_tipo_juridico`.
- A carga grava, para quem entra pela seleção, o tipo que o fez entrar (saae, rpps, consorcio ou
  associacao_de_municipios) e a anotação
  `nome_e_registro_da_receita_discordam` (1 quando o nome e o registro da Receita discordam, 0 quando concordam). Quem
  entra pela atividade fica com o tipo de sempre e a anotação vazia. Na lista da medição de 11/12/2026
  (`analises/contagens/conta_filtro_receita_por_tipo_juridico.py`) são 3.172 órgãos a mais, 507 com a anotação, sem
  contar a associação de municípios com registro 3999, que a lista não traz.

## Sem tag, 12/12/2026 (branch orgaos-vindos-de-contrato)

- A função do banco ganha duas operações de órgão: `orgaos.incluir_os_vindos_de_contrato`
  (`contato/orgao_vindo_do_contrato.py`) põe no cadastro o serviço de água e esgoto, a previdência municipal, o consórcio
  e a associação de municípios que têm publicação e faltam em `orgao`, com o CNPJ, o nome e a cidade da publicação mais
  recente, e `orgaos.sem_publicacao_no_periodo_lido` (`contato/orgao_sem_publicacao.py`) lista os órgãos do cadastro
  sem publicação nos últimos 365 dias. Nenhuma agenda chama as duas.
- A migração `0015_nome_e_registro_da_receita_discordam.sql` põe em `orgao` a coluna da anotação "nome e registro da
  Receita discordam", vazia, a `0016_cidades_que_compoem_cada_consorcio.sql` cria vazia a tabela das cidades de cada
  consórcio (o leitor dela vem na branch cidades-de-cada-consorcio), e a `0017_associacao_de_municipios.sql` põe o
  valor `associacao_de_municipios` na lista fechada de `orgao.tipo` (Ramon, 12/12/2026, 09:19: "Associação de municípios é justamente um alvo que já
  discutimos e já falamos que é alvo nosso"). A agência reguladora intermunicipal com a palavra consórcio no nome passa a
  entrar como consórcio. Os três caminhos de volta estão em `contato/migrations/volta/`.
- No catálogo (`instancias/produtos.toml`), desde 11/12/2026 o fundo de saúde não é comprador separado, o serviço de água
  e esgoto e o instituto de previdência são alvo próprio, e o consórcio de cidades e a associação de municípios recebem
  os 27 produtos.

## Sem tag, 12/12/2026 (branch leitor-pregao-lote-parcial)

- O leitor de pregão, concorrência e inexigibilidade (`rodar_outras_modalidades`, a função de hora em hora) passa a
  guardar o lote parcial quando o Portal cai no meio de um dia, nos dias abertos e na conferência dos 30 dias, pelo
  mesmo `ler_novos(parcial=True)` da reserva e do robô de histórico. As páginas já lidas vão para o bruto, para a
  tabela `publicacao` e para o cursor, o motivo sai em `erro` no resumo da modalidade, e a rodada seguinte continua
  da última página gravada, em vez de reler o dia inteiro. Avançar sem fechar o dia não é erro da rodada, como na
  reserva. Em 11/12/2026 às 05:49 a queda na página 2 do pregão eletrônico fez a rodada das 06:47 reler o dia desde a
  página 1.
- `rodar_modalidade` ganhou o parâmetro `parcial` (desligado por padrão, então o laço de 15 minutos não muda), e a
  `Lista` da conferência ganhou o campo `parcial`, ligado na lista de contratos e nas listas do leitor de hora em hora.

## Sem tag, 11/12/2026 (branch nomes-das-tabelas)

- A migração `0014_nomes_das_tabelas.sql` troca o nome de cinco tabelas pelos nomes que o Ramon escolheu em 09/12 e
  11/12/2026: `publicacao_produto` vira `contrato_potencial`, `leitura_fonte` vira
  `progresso_da_leitura_por_data_e_fonte`, `porta` vira `forma_de_contato`, `runs` vira
  `historico_de_execucao_dos_programas_com_custo_e_erro` e `meta` vira
  `identidade_do_banco_e_ponto_de_parada_de_cada_fonte`. Nenhuma linha é copiada nem apagada. O código, os testes e a
  documentação passam a usar o nome novo. O nome antigo continua respondendo como visão que lê e grava na tabela de
  nome novo, para o pacote antigo da função do banco no intervalo da publicação, para a versão instalada no Mac e para
  os programas de fora do repositório, e as cinco visões saem numa migração seguinte. O caminho de volta está em
  `contato/migrations/volta/0014_nomes_das_tabelas.sql`, e o teste roda a ida, a volta e a ida de novo.
- O `db.py` acha a tabela da identidade do banco pelo nome novo ou pelo antigo, porque a dona do banco é lida antes das
  migrações, e o banco novo nasce com a tabela no nome antigo, que a 0014 troca.
- Catálogo (`instancias/produtos.toml`): o lembrete de consulta e a central de voz deixam de ter o fundo de saúde como
  comprador separado e ficam com a prefeitura, e o consórcio de cidades entra em quem compra dos 27 produtos. O serviço
  de água e esgoto e o instituto de previdência já eram alvo próprio e continuam.

## Sem tag, 11/12/2026 (branch conferencia-na-publicacao)

- A migração 0013 leva a conferência de prorrogação para 5 colunas da tabela `publicacao` (`conferida_em`,
  `fim_da_vigencia_no_contrato`, `fim_da_vigencia_nos_aditivos`, `aditivos` e `rescindido`), copia as linhas da
  tabela `conferencia_de_prorrogacao` e apaga a tabela. As colunas nascem sem valor padrão e a regra de formato
  entra como `NOT VALID`, então a `publicacao` não é regravada nem varrida. A operação `prorrogacoes.gravar` passa
  a atualizar a linha do contrato, e a fila do que reler e a consulta da situação leem as colunas da própria
  `publicacao`, sem a junção.

## Sem tag, 11/12/2026 (branch remove-tabelas-vazias)

- A migração 0012 apaga as 10 tabelas vazias do envio de mensagens, da venda e do Instagram (`varredura`,
  `post_instagram`, `oportunidade`, `conta_envio`, `mensagem`, `resposta`, `bloqueio`, `nao_contatar`,
  `interacao_instagram` e `seguidores_dia`), a visão `gargalo`, o gatilho `porta_apaga_resposta_solta` e as duas
  funções dos gatilhos. Ela só apaga tabela vazia. Saem os módulos `contato/envio.py`, `contato/nao_contatar.py`,
  `contato/instagram.py` e `contato/oportunidade.py`, a função `proxima_porta` do levantamento e os testes deles.
  As listas de cargos passam para `contato/papeis.py`, e `normalizar_numero` passa para `contato/fontes/comum.py`.

## Sem tag, 11/12/2026 (branch banco-backup-7-dias)

- A cópia de segurança automática do banco `contato-venda` passa a guardar 7 dias em vez de 1. O valor
  `RETENCAO_BACKUP_DIAS` do `scripts/aws/criar_banco_rds.sh` sobe para 7, e a instância que já existia foi trocada
  na nuvem no mesmo dia, sem reinício. O `O_QUE_EXISTE.md` ganha a linha da cópia de segurança.

## Sem tag, 10/12/2026 (branch apaga-tabela-compra)

- A publicação só monta a imagem das fontes quando muda um arquivo que entra nela. A etiqueta da imagem passa a
  ser o resumo desses arquivos (`scripts/aws/etiqueta_fontes.py`, como `entradas-3f2a9c1b7d4e5a60`), e a
  etiqueta que já está no ECR não é montada de novo: a definição da tarefa `carga-mapa-fontes` fica na imagem que
  já estava no ar. Antes a etiqueta era a do commit, e toda publicação levava uns 6 minutos a mais.
- A migração 0011 apaga a tabela antiga `compra`. Ela só apaga quando toda compra da tabela está na `publicacao`,
  e não toca em nenhuma linha da `publicacao`. Saem junto a operação `compras.comparar_com_publicacao`, o estudo
  `compras_so_na_tabela_antiga.py` e a permissão do usuário restrito na tabela.

## Sem tag, 10/12/2026 (branch leitor-larga-tabela-compra)

- O leitor de 15 minutos deixa de gravar cada compra na tabela antiga `compra`. A compra lida vai só para a tabela
  `publicacao`, que guarda as mesmas compras desde 08/12/2026, e a falha dessa gravação continua parando a rodada
  sem mexer no cursor. A operação `compras.gravar` saiu da função do banco, com o módulo `contato/compra.py`.
- O resumo da rodada no registro perde o campo `gravadas`, que contava as linhas da tabela antiga, e o
  `scripts/publica.py` passa a contar as compras da rodada pelo campo `publicacoes`.

## Sem tag, 10/12/2026 (branch banco-ocupado-tenta-de-novo)

- O leitor repete a chamada à função do banco quando ela estoura o limite de 15 s, até 2 vezes, com 10 s de pausa
  (`pedir`, em `carga_mapa/compra.py`). Vale para `compras.gravar`, `publicacoes.gravar`, `leituras.gravar` e
  `leituras.ler`, que gravam pela chave ou só leem. Em 10/12/2026, às 06:08, a carga diária das Câmaras segurou a
  trava de escrita do banco por mais de 15 s, e o robô de histórico dos contratos terminou com erro, sem perder dado.
- O erro da função que morre no limite de tempo passa a trazer o texto da AWS ("Task timed out"), no lugar de `None`.

## Sem tag, 09/12/2026 (branches leitor-avisos-outras-modalidades e compra-parada-nao-conta)

- O Portal Nacional ganha um segundo leitor de avisos de compra, a função
  `carga-mapa-leitor-pregao-concorrencia-inexigibilidade`, com relógio de uma rodada por hora, limite de 900 s, chave
  e alarme próprios. Ele lê pregão eletrônico (6), pregão presencial (7), concorrência eletrônica (4), concorrência
  presencial (5) e inexigibilidade (9), grava só na tabela `publicacao` e para em 60 pedidos ao Portal por rodada.
- A consulta da situação deixa de contar como comprando agora a compra que o Portal suspendeu, revogou ou anulou, em
  todas as modalidades. O campo do Portal é o `situacaoCompraId` (1 divulgada, 2 revogada, 3 anulada e 4 suspensa). A
  consulta lê o nome guardado na coluna `situacao` da tabela `publicacao` e a coluna `cancelada`, e a evidência ganha
  o campo `situacao_na_fonte`.
- O bloco `fontes` da consulta e da contagem das situações passa a trazer também as cinco listas do leitor de hora em
  hora (`compra/6`, `compra/7`, `compra/4`, `compra/5` e `compra/9`). Só a lista dos contratos continua entrando na
  regra do órgão lido.

## Sem tag, 08/12/2026 (branch passo4-termos)

- O catálogo `instancias/produtos.toml` ganha os termos de busca de cada produto, como dado: 111 termos em 25
  produtos, cada um com veredito (`entra`, `entra_com_condicao` ou `nao_entra`), outras grafias, palavras acompanhantes,
  palavras que excluem e tipo de evidência. Todos entram com `conferido = false`, porque são sugestão ainda não
  conferida. O programa `scripts/carrega_termos.py` carregou os termos dos arquivos da medição, sem digitação à mão.
- O catálogo ganha os 14 produtos que faltavam, com `venda = false`: a captação conhece e a venda por mensagem não
  enxerga (`config.produtos()` continua devolvendo os 13 de antes, e `config.produtos_da_captacao()` devolve os 27). A
  ouvidoria passa a ter a Câmara como compradora, a ata e a redação legislativa viram duas entradas, e o Processo
  Eletrônico fica como segundo nome do produto `protocolo`.
- A migração `0008_publicacao_produto.sql` cria a tabela `publicacao_produto`, com uma linha por publicação e produto
  casado, o termo que casou e o tipo de evidência copiado do termo.
- O módulo `contato/marca.py` casa o objeto com os termos por palavra inteira, sem acento e sem maiúscula. A gravação
  da publicação grava a marca junto (`contato/publicacao.py`, função `gravar_com_marca`), num ponto de retorno próprio:
  a marca que falha é desfeita sozinha, a publicação entra assim mesmo e o erro volta em `erro_marca`.
- O leitor conta a marca de cada rodada (marcas gravadas, lotes com falha, publicações sem marca e o último erro) no
  campo `marca` do resumo, sem virar erro da rodada (`carga_mapa/publicacao.py` e `carga_mapa/laco.py`).
- A chave `grava_marca` do Terraform (`CARGA_GRAVA_MARCA` no leitor) nasce ligada. Desligada, o leitor manda
  `marcar = false` na operação `publicacoes.gravar` e a publicação entra sem marca.
- A função `recalcular` de `contato/marca.py` refaz a marca do que já está gravado em lotes, uma transação por lote,
  e pode rodar de novo sem duplicar. Na nuvem ela roda pela operação `recalcular_marcas` da função da migração
  (`contato/lambdas/migracao.py`), que devolve a chave para continuar.
- O usuário restrito ganha escrita na tabela da marca (`carga_mapa/permissoes.py`), e o zip da função do banco da venda
  passa a levar o catálogo (`scripts/aws/montar_pacote_lambda.sh`). Nada disso foi aplicado na nuvem.

## Sem tag, 08/12/2026 (branch passo3-contratos)

- A migração `0007_publicacao_contrato.sql` põe na tabela `publicacao` três colunas que o contrato pede: `chave_compra`
  (a compra de origem), `link_fonte` (a página do contrato no Portal) e `tipo` (contrato ou empenho).
- O laço do PNCP ganha a leitura da lista de contratos por data de publicação (`carga_mapa/laco.py`, na função
  `rodar_contratos`), depois das compras da mesma rodada, com página de 500, espera de 55 segundos por pedido e até 10
  páginas por rodada. Cada dia fecha contra o total do Portal no registro de leitura, na lista `contrato`.
- A conferência dos dias fechados vale para os contratos com janela de 365 dias, do dia mais novo para o mais velho, e
  é por ela que os 12 meses passados entram.
- A leitura fica atrás da chave `CARGA_GRAVA_CONTRATOS`, que só vale com a `CARGA_GRAVA_PUBLICACAO` ligada. No
  Terraform ela é a variável `grava_contratos` (`carga_mapa/terraform/variables.tf`), que entra ligada nesta mesma
  publicação. Desligar é uma PR que volta o padrão para falso.
- A migração 0007 e o pacote novo da função do banco sobem pela publicação do GitHub, com a migração antes do
  pacote. A imagem do leitor sobe antes dos dois, e a leitura de contratos só começa depois das compras da rodada,
  com o tempo que sobrar: ela só pede página com mais de 150 segundos de tempo na função.

## Sem tag, 08/12/2026 (branch publicacao/liga-grava-publicacao)

- A chave `grava_publicacao` liga na nuvem: o leitor passa a gravar a tabela `publicacao` e o registro
  `leitura_fonte`, e a reler sozinho o dia com menos de 98% do total do Portal. O padrão da variável em
  `carga_mapa/terraform/variables.tf` vira verdadeiro, depois de a publicação aplicar a migração 0006, conceder as
  permissões e trocar o pacote da função do banco.
- O `scripts/aws/segredo_migracao.sh` passa as variáveis da função pelo parâmetro `--environment`, lido da entrada
  padrão. Com o `--cli-input-json` lido da entrada padrão, o AWS CLI 2.39 devolvia "Invalid JSON received" mesmo com o
  JSON certo, e a URL do dono não chegava à função da migração.

## Sem tag, 08/12/2026 (branch publicacao/migracao-na-vpc)

- A mudança de estrutura do banco da nuvem passa a rodar na função `carga-mapa-migracao`, dentro da rede privada, no
  mesmo lugar da rede que a função do banco. O workflow de publicação a chama depois do `terraform apply`, e a
  publicação para quando ela responde com erro (`contato/lambdas/migracao.py` e `carga_mapa/terraform/migracao.tf`).
- A mesma chamada concede ao usuário restrito as permissões da carga, e o pacote que traz a mudança de banco de
  02/12/2026 do ramo pausado é recusado antes de abrir o banco.
- O workflow troca o pacote da função do banco (`contato-venda-banco`) depois da migração. O zip leva junto o
  `carga_mapa/permissoes.py`.
- A URL do usuário dono entra na função pelo `scripts/aws/segredo_migracao.sh`, do Mac, com login de administrador.
  O Terraform não a escreve, mas a lê junto com a função, e o valor fica no estado dele, no bucket privado.
- O papel do GitHub ganha duas permissões: chamar a função da migração e trocar o código da função do banco.

## Sem tag, 08/12/2026 (branch publicacao/sujeito-imutavel)

- O papel `github-publica-captacao` passa a conferir o sujeito imutável do token do GitHub, que traz o número do dono e
  o do repositório ao lado dos nomes. Com o sujeito só de nomes, a primeira publicação parou no passo da credencial,
  antes de montar a imagem e de rodar o Terraform.

## Sem tag, 08/12/2026 (branch publicacao/github-oidc)

- A publicação na AWS passa a sair do GitHub a cada mudança que entra na main, pelo workflow
  `.github/workflows/publica.yml`: etiqueta gerada no próprio workflow (a versão do pacote mais 7 caracteres do commit),
  imagem do laço montada no runner para arm64 e enviada ao ECR, `terraform plan`, trava e `terraform apply` do mesmo
  plano. A credencial é temporária, por OIDC, sem senha nem chave guardada.
- A trava `scripts/aws/trava_destruicao.py` reprova o plano que apaga ou substitui recurso, e o apply não roda. A única
  substituição que passa é a revisão nova da definição de tarefa do ECS.
- O estado do `carga_mapa/terraform` sai do arquivo do Mac e vai para um bucket do S3 só dele (backend `s3` com
  `use_lockfile`). O bucket de dados ganha `prevent_destroy`.
- A pasta nova `infra/github` é um Terraform à parte, aplicado com login de administrador: o bucket do estado, o
  provedor OIDC do GitHub e o papel `github-publica-captacao`, que só aceita este repositório na branch main, só
  escreve em recurso `carga-mapa-*` e não apaga recurso.
- O workflow aplica a pasta inteira, sem `-target`, então a função da reserva passa a usar a mesma imagem do laço. A
  chave `grava_publicacao` continua desligada, e a migração, o pacote das funções banco e porta e a imagem das fontes
  continuam saindo do Mac.

## Sem tag, 08/12/2026 (branch captura/publicacao-registro-leitura)

- A migração `0006_publicacao.sql` cria a tabela única `publicacao` (uma linha por compra, contrato ou ata, de qualquer
  fonte, com a chave fonte mais chave dentro da fonte) e o registro de leitura `leitura_fonte` (por fonte, por lista e
  por dia: o total que a fonte disse ter, o total que o banco tem e quando leu). A tabela `compra` continua como está.
- A Lambda banco ganha as operações `publicacoes.gravar`, `leituras.gravar` e `leituras.ler` (`contato/publicacao.py`),
  e o usuário restrito ganha a escrita nas duas tabelas (`carga_mapa/permissoes.py`).
- O laço do PNCP grava cada compra lida também na `publicacao` e grava a linha de cada dia lido no registro
  (`carga_mapa/publicacao.py`), atrás da chave `CARGA_GRAVA_PUBLICACAO`, que nasce desligada.
- Com a chave ligada, o laço confere a cada rodada os dias fechados dos últimos 30 dias e relê do PNCP o dia sem linha
  no registro ou com menos de 98% do total no banco, do mais novo para o mais velho, em lotes de 10 páginas e até 30
  páginas por rodada (`reler_incompletos`, em `carga_mapa/laco.py`). O dia relido até o fim que continua abaixo espera
  24 horas, e o que continua abaixo dois dias depois vira o evento `leitura.incompleta`, que a regra nova de
  `carga_mapa/terraform/alerta.tf` manda ao tópico de alerta por e-mail.
- O tempo máximo da função do laço passa de 2 para 10 minutos no Terraform, e ela para de pedir página quando faltam 2
  minutos, porque um pedido ao PNCP leva até 108 s no pior caso.
- Nada foi publicado na nuvem. A ordem de subida está em `carga_mapa/README.md`.

## Sem tag, 08/12/2026 (branch carga/leitor-dias-abertos)

- O laço do PNCP (`carga_mapa/laco.py`) mantém ontem e anteontem abertos: cada rodada lê o fim da lista de hoje e
  depois o das listas dos dois dias anteriores, cada dia com o seu cursor, e o teto de páginas vale para os três
  juntos. O PNCP entrega o fim da lista de um dia depois da meia-noite (em 11 de 15 dias úteis medidos em 08/12/2026,
  de 30% a 81% das dispensas do dia), e o laço fechava o dia na primeira rodada depois da meia-noite, o que deixou a
  tabela `compra` com 26.387 das 45.473 dispensas publicadas de 16/11 a 07/12/2026 (58%). O arquivo de estado guarda
  o cursor de hoje no nível de cima, como antes, e os dos dias abertos em `abertos`, e o estado antigo continua sendo
  lido. A linha de log de cada rodada ganha o campo `dias`, com os dias pedidos. Na nuvem a função ainda roda a
  `carga-mapa-laco:0.5.7`, e a publicação pede imagem nova e `terraform apply` só da função do laço. Na primeira
  rodada da versão nova, ontem e anteontem são relidos do começo, e a compra ainda aberta desses dias repete o evento.

## Sem tag, 08/12/2026 (branch doc/o-que-existe-captacao)

- O repositório ganha o `O_QUE_EXISTE.md`, na raiz: o documento único do sistema de captação, com a lista do que
  existe (e onde fica cada peça) e a lista do que ainda não existe. A primeira versão cobre a leitura das compras do
  PNCP e o que liga uma compra a cidade, órgão e produto, tirada do levantamento de 08/12/2026.
- O teste `tests/test_o_que_existe.py` reprova o ramo que muda código sem mudar o documento. Ele compara o ramo com o
  ponto em que saiu da `origin/main`, e conta como código todo arquivo dentro de uma pasta, fora `tests`, `docs`,
  `.github`, `.githooks` e `.claude`. O job `test` da CI passa a baixar o histórico inteiro (`fetch-depth: 0`), porque
  a cópia rasa não tem a `origin/main`. Sem código novo no pacote, sem migração e sem etiqueta.

## Sem tag, 07/12/2026 (branch transitolandia-inativa-2026-12-07)

- A Transitolândia sai do catálogo de produtos da venda por enquanto. O bloco `[produtos.transitolandia]` de
  `instancias/produtos.toml` ganha `ativo = false`, e `config.produtos()` passa a devolver só os ativos, que são 12.
  `oportunidade.criar` e `envio.conferir_produto` recusam o produto como fora do catálogo, e a trava da venda continua
  valendo nele. `config.produtos(com_inativos=True)` devolve os 13 blocos do arquivo.
- Para a Transitolândia voltar, a linha `ativo = false` sai do bloco dela. Nenhuma migração e nenhum dado do banco
  mudam, nem na saída nem na volta.

## Sem tag, 03/12/2026 (branch texto/conversa-30-minutos)

- A conversa que a mensagem da Bring Data oferece aos órgãos passa de 20 para 30 minutos em
  `contato/texto/copy_venda.md` (o link da agenda, o fim da mensagem e a regra do prazo), para casar com a página de
  agendamento, que passa a ter 30 minutos. O teste da copy confere os 30 minutos. Sem imagem nova e sem etiqueta,
  porque o texto só entra nas provas do Sonnet e do lote, que leem o arquivo do pacote.

## Sem tag, 17/11/2026 (branch fluxo/portal-fora-da-rodada)

- O leitor do portal da prefeitura (`carga_portal_prefeitura`) sai do fluxo diário (`carga_mapa/fluxos/
  carga_diaria.yaml.tftpl`), que passa de 13 para 12 tarefas. Na prova de 17/11/2026, 22 de 100 portais recusaram o
  pedido vindo da nuvem (HTTP 403), e o site que recusa fica marcado em `meta` e não é tentado de novo. A rodada de
  18/11/2026 às 06:00 leria até 600 prefeituras da Virgínia e gastaria as prefeituras ainda não tentadas, que a prova
  das regiões (a mesma leitura saindo da Virgínia e de São Paulo) precisa.
- O leitor do PNCP (`carga_pncp_assinatura`) e as outras 11 tarefas continuam como estavam. O job do portal continua
  na imagem `carga-mapa-fontes:0.5.10` e roda à mão. Sem imagem nova e sem etiqueta: a subida é só o `terraform apply`
  no arquivo do fluxo diário e no fluxo diário.

## v0.5.10, 17/11/2026

- A etiqueta leva as duas seções "Sem tag" abaixo, das PRs #37 e #38, que entraram na main depois da v0.5.9: os dois
  leitores de pessoa no fluxo diário, a prefeitura sem pessoa no fim da fila dos dois leitores e o curso de treinamento
  no catálogo de produtos.
- A subida tem dois passos: a imagem `carga-mapa-fontes:0.5.10` e o `terraform apply` na definição da tarefa da
  varredura, que já existe. O plano roda inteiro, sem `-target`, e o apply só sai quando o plano mostra só a troca da
  imagem da varredura. Esta versão não tem migração. A Lambda `contato-venda-banco` fica como está, porque nada do que
  ela roda mudou: os dois leitores rodam só na imagem da varredura, e o catálogo de produtos não entra no zip dela.
  Nenhum recurso novo entra na AWS.
- `contato.__version__` passa a 0.5.10, e a imagem da varredura é a `carga-mapa-fontes:0.5.10`. O laço continua na
  `carga-mapa-laco:0.5.7`, porque nada da pasta `carga_mapa` que ele usa mudou. O fluxo diário já tem as duas tarefas
  dos leitores desde a PR #37, que foi aplicada na AWS no mesmo dia.

## Sem tag, 17/11/2026 (branch carga/fila-leitores-e-curso)

- A prefeitura em que o leitor não acha pessoa vai para o fim da fila, nos dois leitores. A fila andava na ordem do
  CNPJ, então as 20 de 200 que ficaram sem pessoa no `carga_pncp_assinatura` e as 12 de 100 que não abriram no
  `carga_portal_prefeitura`, na rodada de 17/11/2026, voltariam todo dia para a frente e gastariam o teto de
  prefeituras (`--max-orgaos`) antes das que ainda não tinham sido lidas.
- A tentativa que não dá pessoa grava em `meta` a chave `<leitor>.tentativa.<cnpj>`, com o dia e o motivo
  (`2026-11-18 sem_edital`, `2026-11-18 dns`). No PNCP os motivos são `sem_edital`, `sem_assinatura` e `falha_rede`, e
  no portal é o motivo de nenhum dos sete endereços ter aberto, ou `erro_do_leitor`. A rodada ordena a fila pelo
  `comum.fila`: primeiro as prefeituras sem marca, na ordem do CNPJ, e depois as marcadas, da tentativa mais antiga
  para a mais nova.
- Quando uma tentativa posterior dá pessoa (PNCP) ou o site abre (portal), o motivo vira `ok` e a prefeitura sai do
  fim da fila. A linha é trocada e nunca apagada, porque o usuário restrito da tarefa na nuvem só lê, insere e
  atualiza em `meta` (`carga_mapa/permissoes.py`). A saída de cada leitor ganha o contador `do_fim_da_fila`.
- A marca do site que bloqueia o leitor do portal (`portal_prefeitura.bloqueado.<cnpj>`) fica como estava, e o site
  bloqueado continua fora da fila.
- O catálogo `instancias/produtos.toml` ganha o campo `implantacao` nos 13 produtos, com a frase "Cada sistema já vem
  com o curso de treinamento de como usar, dentro da implantação.". O curso fica dentro da implantação em vez de virar
  produto ou serviço à parte, e o campo não diz formato, duração nem quem dá o curso.
- Oito testes novos: a ordem da fila e a marca (`tests/test_fontes_comum.py`), a rodada de cada leitor com teto
  (`tests/test_pncp_assinatura.py` e `tests/test_fontes_portal_prefeitura.py`), a gravação da marca pelo usuário
  restrito (`tests/test_banco_restrito_carga.py`) e a frase em todo produto (`tests/test_conserto_banco.py`). Os
  testes de rodada falham sem a mudança nos leitores. A suíte passou de 1.211 para 1.219 testes.

## Sem tag, 17/11/2026 (branch carga/leitores-no-fluxo-diario)

- O fluxo diário (`carga_mapa/fluxos/carga_diaria.yaml.tftpl`) ganha duas tarefas depois do `dom_amm`, lado a lado: a
  `carga_pncp_assinatura` (`--instancia venda --uf MG --max-orgaos 300`) e a `carga_portal_prefeitura` (`--instancia
  venda --uf MG --max-orgaos 600`). Até aqui nada chamava os dois leitores de pessoa na nuvem. O fluxo passa de 11
  para 13 tarefas, e o `dbt` continua esperando só o `dom_amm`, porque as tabelas derivadas são visões.
- O teto de cada leitor sai da prova de 17/11/2026 na revisão 11 da tarefa `carga-mapa-fontes` (imagem 0.5.9), uma
  rodada de cada. O leitor do PNCP terminou em 1.780,8 s com `--max-orgaos 200`: 893 s na consulta das 7.172 compras
  de 45 dias e 4,44 s por prefeitura. Ele gravou 228 pessoas e 144 portas de e-mail de licitação, e 749 das 853
  prefeituras de MG tinham compra na janela. O leitor do portal terminou em 182,8 s com `--max-orgaos 100`: 67 sites
  abriram, 21 responderam 403 na entrada, 1 respondeu 403 no meio da leitura e 12 não abriram em nenhum dos sete
  padrões de endereço. Ele gravou 379 pessoas e 561 portas. Por essa medida, 300 prefeituras do PNCP levam perto de
  37 minutos e 600 do portal perto de 18, dentro da hora que o MWAA Serverless dá a cada tarefa.
- O que a prova mostrou e esta mudança não conserta. Da nuvem, 22 de 100 portais responderam 403, contra 3 de 40 na
  amostra de 29/10/2026 do cabeçalho do leitor, feita antes de a tarefa existir na AWS. O site que bloqueia fica
  marcado em `meta` (`portal_prefeitura.bloqueado.<cnpj>`) e não é tentado de novo, de nenhuma máquina. A prefeitura
  que não deu pessoa (20 de 200 no PNCP) e a que não abriu (12 de 100 no portal) voltam todo dia na frente da fila, que
  anda na ordem do CNPJ, e gastam o teto.
- A tarefa não tem a chave `anthropic`, então os dois leitores rodam só pela regra. Na prova, 13 editais e 15 páginas
  de secretarias ficaram sem a leitura do modelo.
- O teste novo em `tests/test_carga_mapa.py` confere o comando, as opções contra o argparse de cada job, a dependência
  e o teto pela medida da prova, com 20 minutos de folga na hora da tarefa. Ele falha sem as duas tarefas no YAML.
- Esta mudança não cria etiqueta nem imagem. Na AWS mudam o arquivo do fluxo no S3 e o fluxo `carga-mapa-diario`, por
  `terraform apply`, e nenhum recurso novo entra.

## v0.5.9, 17/11/2026

- A etiqueta leva as três seções "Sem tag" abaixo, das PRs #33 a #35, que entraram na main depois da v0.5.8: o segundo
  número de WhatsApp antes do e-mail com a pausa só do chip bloqueado, a trava da venda por produto com a migração 0005
  e o `poppler-utils` na imagem da varredura.
- A subida segue a ordem da v0.5.8: a migração 0005 no banco da venda (`python -m contato.db migrar venda`, com a URL
  do dono), o zip novo na Lambda `contato-venda-banco` (`scripts/aws/montar_pacote_lambda.sh venda`), a imagem
  `carga-mapa-fontes:0.5.9` e o `terraform apply` com `-target` só na definição da tarefa da varredura, que já existe.
  Nenhum recurso novo entra na AWS.
- `contato.__version__` passa a 0.5.9, e a imagem da varredura é a `carga-mapa-fontes:0.5.9`, a primeira que leva o
  `pdftotext`. O laço continua na `carga-mapa-laco:0.5.7`, porque a PR #35 mexeu só no alvo `fontes` do Dockerfile.
- Os leitores `carga_pncp_assinatura` e `carga_portal_prefeitura` continuam fora da agenda, e esta etiqueta não roda
  nenhum dos dois.

## Sem tag, 17/11/2026 (branch carga/poppler-na-imagem)

- A imagem da varredura (`carga_mapa/Dockerfile`, alvo `fontes`) passa a instalar o `poppler-utils`, o pacote do Debian
  que traz o `pdftotext`. O leitor `carga_pncp_assinatura` tira o texto do edital em PDF por esse programa, e a
  `carga-mapa-fontes:0.5.8` nasceu sem ele. Nela o `texto_pdf` avisa "pdftotext nao encontrado" e devolve vazio, o
  órgão conta como `sem_edital` e a rodada não grava pessoa nem porta. O edital em DOCX não passa pelo programa. O que
  o leitor faz sem o programa não mudou.
- A imagem que está no ECR continua sendo a 0.5.8, sem o programa. O conserto chega à nuvem com a próxima imagem
  construída desta receita, e esta mudança não cria etiqueta nem sobe imagem.
- O teste novo em `tests/test_carga_mapa.py` lê o alvo `fontes` do Dockerfile e falha sem a instalação. A prova rodou
  na base `python:3.13-slim` (Debian 13): sem o pacote, `shutil.which("pdftotext")` devolve `None`, e com ele o
  programa fica em `/usr/bin/pdftotext` (poppler-utils 25.03.0) e o comando do leitor lê um PDF de uma linha.

## Sem tag, 17/11/2026 (branch envio/trava-por-produto)

- A mensagem guarda o produto que ela oferece: a migração `0005_mensagem_produto.sql` cria `mensagem.produto` (o
  identificador do catálogo `instancias/produtos.toml`, nulo na mensagem sem produto e nas linhas que já existem), e
  `envio.registrar` e `envio.recusa` recebem `produto`. O registro recusa o produto que não está no catálogo e qualquer
  produto no partido. O produto não entra na chave de envio.
- A trava da venda (`envio.PAPEIS_FORA_DA_VENDA`) passa a recusar os oito cargos só na mensagem de um produto da lista
  `[trava_da_venda] produtos` do catálogo (`config.produtos_com_trava`) e na mensagem sem produto
  (`envio.trava_vale_no_produto`). `envio.marcar_enviando` lê o produto da própria mensagem. A lista entra com os 13
  produtos do catálogo, então nenhuma mensagem que era recusada passa a sair: a trava só abre num produto quando o
  identificador dele sair da lista. A lista ausente, com produto fora do catálogo ou repetido levanta `ConfigError`.
- A migração 0005 chega ao RDS só na próxima etiqueta com deploy. O pacote da Lambda `banco` não leva o catálogo
  `instancias/produtos.toml`, e hoje nenhuma Lambda chama o envio. O remetente que rodar na nuvem leva o catálogo junto.

## Sem tag, 17/11/2026 (branch envio/segundo-numero-e-pausa-do-chip)

- O número sem WhatsApp de uma pessoa (o 131026 da Meta ou a resposta `sem_whatsapp`) abre o segundo número de
  WhatsApp dela antes do e-mail (`levantamento.proxima_porta`). Antes abria o e-mail da equipe primeiro. Quando o
  segundo número também não entrega, a vez é do e-mail. O caminho barrado (a nossa conta ou o 131049) continua
  abrindo o e-mail, porque não diz nada do número.
- O aviso de conta bloqueada no WhatsApp pausa só o chip por onde a mensagem saiu (`envio.pausar_canal` com
  `conta_id`), e o chip reserva continua enviando. Sem o chip gravado na mensagem, e no e-mail, a pausa pega o canal
  inteiro, como antes. O aviso sai uma vez por chip pausado.

## v0.5.8, 17/11/2026

- A etiqueta leva as quatro seções "Sem tag" abaixo, das PRs #28 a #31, que entraram na main depois da v0.5.7: a fila
  com a pausa do canal e a migração 0004, o vice-governador fora da venda, o pedido de código no ciclo do erro comum e
  o levantamento no fim da rodada dos leitores do PNCP e do portal da prefeitura.
- A subida segue a ordem da v0.5.7: a migração 0004 no banco da venda (`python -m contato.db migrar venda`, com a URL
  do dono), o zip novo na Lambda `contato-venda-banco` (`scripts/aws/montar_pacote_lambda.sh venda`), a imagem
  `carga-mapa-fontes:0.5.8` e o `terraform apply` com `-target` só na definição da tarefa da varredura, que já existe.
  Nenhum recurso novo entra na AWS.
- `contato.__version__` passa a 0.5.8, e a imagem da varredura é a `carga-mapa-fontes:0.5.8`, porque o pacote
  `contato` que ela leva mudou. O laço continua na `carga-mapa-laco:0.5.7`, porque nada da pasta `carga_mapa` mudou.

## Sem tag, 17/11/2026 (branch captura/levantamento-leitores)

- Os leitores `carga_pncp_assinatura` e `carga_portal_prefeitura` entram em `levantamento.JOBS_DE_CAPTURA`, então o
  molde chama `levantamento.ordenar_pendentes` no fim da rodada deles, como já fazia na `carga_fontes`. Antes, a porta
  de licitação do edital e o telefone, o e-mail e o formulário do site ficavam com `ordem` nula até a rodada das 08:00,
  e nesse intervalo a escolha da próxima porta os punha no fim da fila do órgão. Nenhuma regra de ordem mudou. Os dois
  testes novos em `tests/test_porta.py` rodam cada leitor com fixture e conferem a ordem na mesma rodada.

## Sem tag, 16/11/2026 (branch envio/pede-codigo-ciclo-comum)

- O pedido de código da plataforma (classe `conta` em `envio.marcar_falha`) passa a seguir o ciclo do erro comum:
  espera do `.toml` (5, 30 e 120 minutos nos passos fixos), uma tentativa gasta a cada volta e a trava com o aviso de
  mensagem travada no limite. Antes ele voltava para a fila na hora e sem gastar tentativa, e com o remetente no ar
  seria tentado de novo a cada rodada, sem limite. Ele continua sem pausar o canal, com `erro` começando por `conta: `
  na fila e o aviso de conta uma vez por canal na primeira vez.

## Sem tag, 16/11/2026 (branch envio/vice-governador-fora-da-venda)

- A trava da venda passa a recusar também o vice-governador (`envio.PAPEIS_FORA_DA_VENDA`), e com ele os oito papéis
  da eleição geral que a venda guarda ficam fora do envio. Nenhuma migração nova: o papel `vice_governador` já existe
  desde a 0002.

## Sem tag, 16/11/2026 (branch fila-envio-2)

- A pausa do canal na fila de envio. O aviso explícito de conta bloqueada (classe nova `bloqueio`) pausa só as contas
  daquele canal (`envio.pausar_canal`, com linha em `bloqueio` e `acao = 'pausa_canal'`), e o outro canal continua.
  `envio.conferir_bloqueios`, chamada pelo remetente de 30 em 30 minutos, solta o canal quando a plataforma mostra a
  conta liberada, e na dúvida deixa pausado. O aviso sai na hora, uma vez por pausa. Erro comum e pedido de código não
  pausam. A migração 0004 (`0004_bloqueio_pausa_canal.sql`) põe `pausa_canal` na lista de `acao`.
- O caminho barrado (erro `conta: ` ou `espera_24h: `) só volta a enviar se o órgão ainda não respondeu por outro
  canal. Respondeu: `marcar_enviando` fecha a mensagem com `erro = 'respondeu por outro canal'` e recusa.
- O erro 131049 da Meta (classe nova `espera_24h`) abre a porta de e-mail na hora e devolve a mensagem de WhatsApp para
  a fila 24 horas depois, gastando uma tentativa.
- Depois do WhatsApp que não entregou (131026, `sem_whatsapp`, 131049, conta parada), o levantamento abre a porta de
  e-mail do órgão antes da ordem. Sem porta de e-mail livre, vale a ordem.
- `retomar_travada` devolve a mensagem com o ciclo inteiro (`tentativas` volta a 0).
- O aviso de mensagem travada e de conta bloqueada sai pelo tópico do SNS do alerta das cargas
  (`envio.avisar_por_sns`, chaves `aviso_topico` e `aviso_regiao` nos dois `.toml`). `nuvem.cliente` aceita a região.
- A trava da venda passa a recusar também o deputado distrital, o presidente e o vice-presidente
  (`envio.PAPEIS_FORA_DA_VENDA`, a única lista de cargos dela). Ela vale por enquanto em toda mensagem da venda, porque a
  mensagem ainda não sabe o produto. O vice-governador fica fora.

## v0.5.7, 16/11/2026

- O laço do PNCP (`carga_mapa/laco.py`), que consulta o portal de 15 em 15 minutos, passa a gravar no banco cada compra
  que leu, aberta ou não, além de guardar o bruto no S3 e publicar a `compra.aberta`. A gravação vai em lotes de 100
  para a operação nova `compras.gravar` da Lambda `contato-venda-banco` (`contato/compra.py`), a única peça da nuvem que
  abre o RDS, então o laço continua fora da VPC e nenhum recurso novo entra na AWS: o papel do laço ganha
  `lambda:InvokeFunction` nessa função e a Lambda ganha a variável `CARGA_FUNCAO_BANCO` (variável `funcao_banco` do
  Terraform, vazia desliga a gravação). Banco fora para a rodada antes do cursor, e a rodada seguinte lê e grava de novo.
- A migração 0003 (`0003_compra.sql`) cria a tabela `compra`, com os campos do evento, as três horas do PNCP com
  `-03:00`, `lido_em` da primeira leitura e `atualizado_em` da última. `carga_mapa/permissoes.py` dá ao `contato_lambda`
  a escrita nela. O catálogo da Lambda do banco passa a dizer "16 de 16".
- A etiqueta leva também a fila de envio da seção "Sem tag" abaixo, que entrou na main antes desta versão.
- `contato.__version__` passa a 0.5.7, e a imagem do laço é a `carga-mapa-laco:0.5.7`.

## Sem tag, 16/11/2026 (branch fila-envio)

- A fila de envio com nova tentativa (engenharia 3.4, roadmap 3.8 e 4.2), em `contato/envio.py`, sem tabela nem migração
  nova. `marcar_falha` grava a falha que o remetente recebe: a passageira volta para a fila com a espera do `.toml`
  (a primeira vez mais 3, com 5, 30 e 120 minutos, e no passo `resposta` 5 e 30 minutos, pela chave nova
  `espera_minutos_resposta`), e a falha depois da última espera trava a mensagem em `falhou` passageira com um aviso
  por e-mail. A permanente fecha a mensagem e a porta na primeira vez. O erro de conta volta a mensagem para a fila
  sem gastar tentativa e avisa uma vez por canal, e a pausa do canal fica em `pausar_canal`, sem comportamento, até
  a decisão. `prontas` lê a fila pela hora, `travadas` e `paradas_por_conta` listam o que parou, `retomar_travada`
  devolve a travada, e `python -m contato.envio travadas` imprime as listas. Teste em `tests/test_fila.py`.
- O levantamento abre a porta seguinte do órgão quando a primeira mensagem de WhatsApp está parada pela nossa conta.
- A venda recusa o envio a governador, senador, deputado federal e deputado estadual (`envio.PAPEIS_FORA_DA_VENDA`).

## v0.5.6, 16/11/2026

- O alerta por e-mail das cargas (`carga_mapa/terraform/alerta.tf`). Três regras do EventBridge no barramento padrão
  publicam num tópico do SNS com inscrição de e-mail (variável `email_alerta`). A `tarefa_parou_com_erro` pega todo
  contêiner do cluster que parou com código diferente de 0 ou não subiu, e é a única que vê a falha da carga mensal,
  porque o fluxo mensal não espera o contêiner. A `glue_da_receita_falhou` pega o job da Receita em FAILED, TIMEOUT ou
  ERROR. A `fluxo_falhou` pega a execução dos dois fluxos que falhou ou passou do tempo e a tarefa do fluxo que passou
  do tempo. O e-mail diz o comando, o código de saída, o motivo e onde fica o log. Custo zero: os eventos dos serviços
  da AWS não cobram, e o SNS dá 1 milhão de publicações e 1.000 e-mails por mês no plano gratuito e no pago.
- O fluxo mensal põe um teto de tempo em cada comando (`timeout -k 60`, variáveis `teto_receita_horas`, 6, e
  `teto_tse_horas`, 1). O comando que passa do teto sai com 124, o contêiner sai com 124 e o alerta manda o e-mail.
- `contato.__version__` passa a 0.5.6. A imagem da varredura continua a 0.5.5, porque nada dentro dela mudou.

## v0.5.5, 16/11/2026

- O download das fontes (`contato/fontes/comum.py`, `baixar`) confere o arquivo depois de cada tentativa. Arquivo vazio
  ou `.zip` que não abre sai do disco, e o download recomeça do zero depois de uma espera que cresce (`ESPERAS_S`: 30,
  60, 120 e 240 segundos, 7 minutos e meio no pior caso). Se a quinta tentativa também vem ruim, sai
  `DownloadInvalido`, com o nome do arquivo e o motivo, e o comando de download para com código 1. Antes, o arquivo só
  era conferido quando o servidor mandava Content-Length, e na rodada da Receita de 16/11/2026 o Estabelecimentos6 e o
  7 chegaram com 0 bytes, passaram como baixados e pararam a extração em "File is not a zip file". A conexão cortada
  no meio (`DownloadIncompleto`) continua como era: sai na hora e o pedaço fica no disco para a retomada.
- `carga_mapa/receita_nuvem.py` confere os 20 zips antes da extração (`conferir_zips`). Zip que falta, vazio ou que não
  abre para a rodada com `ZipsRuins` e a lista de todos os ruins, antes de apagar ou subir qualquer coisa no S3. Na
  rodada de 16/11 a extração subiu 4,7 GB dos seis primeiros zips antes de parar.
- O IBGE tenta a API uma vez só, sem espera, porque a DTB é a segunda via dela, e a DTB de um ano que vem ruim cede a
  vez ao ano anterior, como o 404.
- O bucket ganha a regra de ciclo de vida `apaga-o-bruto-da-receita`: `bruto/receita/` sai em 35 dias, o mesmo prazo de
  `receita/mes=` (variável `dias_dos_pedacos_receita`). A rodada de 16/11 deixou ali 0,82 GB de zips de Empresas que
  nenhuma regra apagava. O Terraform fica pronto e não foi aplicado.
- `contato.__version__` passa a 0.5.5.

## v0.5.4, 16/11/2026

- A venda passa a guardar o presidente e o vice-presidente eleitos em 2022 (16/11/2026), ligados a `pessoa.uf = 'BR'`.
  `tse.PAPEIS_DA_VENDA` ganha `presidente` e `vice_presidente`, e o não eleito do BR continua fora da venda. O envio não
  muda: os dois papéis não estão em nenhuma das listas de `contato/envio.py`.
- A varredura do TSE em `carga_mapa/fontes.py` roda nas 27 UFs e no BR (`UFS_TSE`, `ufs_padrao`) quando o comando não
  passa `--ufs`. As outras fontes continuam nas 27 UFs. O fluxo mensal chama o TSE sem `--ufs`, então o BR entra na carga
  mensal junto com a imagem desta versão.
- A regra de ciclo de vida do ECR ganha a prioridade 2: a imagem sem etiqueta expira um dia depois do envio. A parte que
  um índice com etiqueta ainda cita não expira antes do índice, então a regra só leva as partes de uma versão expirada.
- `contato.__version__` passa a 0.5.4.

## v0.5.3, 16/11/2026

- A venda volta a guardar do TSE só os eleitos que ocupam o cargo (16/11/2026), o que desfaz a parte da venda da v0.5.2.
  `tse.papeis_da_instancia("venda")` devolve `PAPEIS_DA_VENDA`: prefeito, vice e vereador de 2024, e governador,
  vice-governador, senador e os três deputados de 2022. Suplente e não eleito ficam fora da venda.
- O partido guarda todo candidato do TSE, eleito ou não, prefeito e vice incluídos (`PAPEIS_TSE`). O envio não muda:
  `envio.conferir_linha_legal` continua recusando no partido a mensagem para prefeito, vice e os agentes públicos dos
  órgãos (`PAPEIS_NUNCA_NO_PARTIDO`), e na venda para suplente, não eleito e liderança. O teste novo carrega o prefeito no partido e confere a recusa.
- A carga do TSE lê também a eleição geral de 2022 (`tse.GERAL_2022`, zips `consulta_cand_2022.zip` e
  `rede_social_candidato_2022.zip`). `tse.carregar_uf` carrega as eleições que a UF tem (`tse.eleicoes_da_uf`): a
  municipal de 2024 em 26 UFs, a geral de 2022 nas 27, e no DF só a geral. A UF `BR` traz o presidente e o
  vice-presidente, só com `carga_fontes --fonte tse --uf BR`, e a venda não guarda os dois.
- A migração 0002 (`0002_pessoa_uf.sql`) dá à pessoa a coluna `uf`, para o candidato da eleição geral ficar ligado ao
  estado. A regra do lugar passa a ser órgão, cidade ou estado, um só (`pessoa_lugar_check`), a lista de papéis ganha os
  oito da eleição geral, e a visão `destino` mostra `COALESCE(municipio.uf, pessoa.uf)`. Linha que já existe passa nas
  regras novas sem mudar nada. O catálogo da Lambda do banco (`contato/lambdas/banco.py`) conta uma vez só a visão
  que uma migração mais nova recria, e continua dizendo "4 de 4".
- A varredura do TSE em `carga_mapa/fontes.py` volta a rodar nas 27 UFs, o DF incluído, e a linha de JSON perde a chave
  `puladas`. O fluxo mensal chama o TSE sem `--ufs`, e esse YAML só sobe junto com a imagem desta versão, porque a 0.1.4
  para no DF com KeyError.
- A regra de ciclo de vida do ECR passa a guardar as 10 imagens com etiqueta mais novas (antes eram 3 imagens de
  qualquer tipo). O Terraform fica pronto e não foi aplicado.
- `contato.__version__` passa a 0.5.3.

## v0.5.2, 16/11/2026

- A carga do TSE na venda grava também os não eleitos e os suplentes de 2024 (16/11/2026), com as portas que eles
  declararam. Antes ela lia todos os candidatos e gravava só prefeito, vice e vereador eleitos.
  `tse.papeis_da_instancia("venda")` devolve os cinco papéis do TSE (`PAPEIS_TSE`), e o partido continua sem prefeito
  e vice. O não eleito e o suplente ficam ligados à cidade, sem órgão, e entram com a mesma `base_legal` da venda.
- O envio não muda: `envio.conferir_linha_legal` continua recusando a mensagem de venda para `nao_eleito`, `suplente`
  e `lideranca` (`envio.PAPEIS_NUNCA_NA_VENDA`). O teste novo carrega o TSE na venda e confere que `envio.recusa` barra
  as portas dos dois e deixa livre a do prefeito.
- Na base de teste, a carga da venda passa de 6 para 8 pessoas do TSE (mais 1 suplente e 1 não eleito) e de 3 para 5
  portas.
- `contato.__version__` passa a 0.5.2.

## v0.5.1, 16/11/2026

- A carga mensal do mapa passa a rodar sozinha no fluxo do Airflow (16/11/2026). A definição da tarefa da varredura
  ganha `CONTATO_RECEITA_COMPARTILHAMENTO` (variável `receita_compartilhamento` do Terraform), sem a qual o download da
  Receita parava no primeiro zip, e sem parâmetro no SSM.
- O TSE pula o Distrito Federal, que não tem eleição municipal (`SEM_ELEICAO_MUNICIPAL` em `carga_mapa/fontes.py`). Antes
  a carga do DF parava com KeyError e a varredura do TSE saía com código 1 com as outras 26 UFs gravadas. A linha de
  JSON da varredura conta a UF em `puladas`.
- O fluxo mensal tem uma tarefa só, `receita_e_tse`: o mesmo contêiner roda a Receita e, quando o comando dela termina
  (Glue incluído), o TSE, numa pasta própria e com as 26 UFs. O contêiner sai com o maior código dos dois.
- Toda tarefa dos dois fluxos tem `retries: 1`. A descrição de cada fluxo leva o resumo MD5 do YAML, para o Terraform
  atualizar o fluxo quando o YAML muda (o serviço guarda uma cópia do YAML na criação).
- A regra de ciclo de vida do bucket apaga a extração mensal da Receita (`receita/mes=<mês>/`) 35 dias depois da
  gravação (variável `dias_dos_pedacos_receita`).
- `PyYAML==6.0.3` entra em `requirements.txt`, e os testes dos fluxos em `tests/test_carga_mapa.py`, que eram pulados
  sem ele, passam a rodar no Mac e na CI.
- `contato.__version__` passa a 0.5.1.

## v0.5.0, 16/11/2026

- O juiz por IA entra no gateway (16/11/2026): `modelo.julgar(instancia, mensagem, dados, canal=, tom=)` confere a
  mensagem antes de ela sair e devolve um `Veredito` com `aprovado` e os `motivos` (critério, trecho e explicação). O
  Haiku confere nome, cargo, número, data, órgão e tom contra os dados que o redator recebeu, pela tarefa `julgar`,
  com o esquema JSON do veredito em `output_config.format` e o bloco fixo do juiz no cache. O tamanho é contado no
  código antes da chamada (120 palavras no e-mail, 400 caracteres no WhatsApp e 500 no Instagram, os limites de sessão
  do desenho de 21/10), e a mensagem acima do limite é reprovada sem chamar o modelo. O veredito falha fechado:
  qualquer motivo reprova, o reprovado sem motivo ganha o motivo `juiz`, e a resposta fora do esquema levanta
  `JuizSemVeredito` com o custo já gravado em `runs`.
- A prova do juiz entra em `python -m contato.modelo provar venda --juiz`. Um e-mail com os fatos iguais aos dados
  passa, e o mesmo e-mail com o cargo trocado (o caso de Alfenas: "secretário de Obras" quando os dados dizem
  secretária municipal de Fazenda) é reprovado com motivo de cargo. A pessoa da prova é inventada. A prova real de
  16/11, com o texto final, deu a aprovada sem motivo e a reprovada só com o motivo de cargo em duas rodadas seguidas,
  por US$ 0,00058 e US$ 0,00051 (duas chamadas cada, com o bloco do juiz lido do cache). Numa rodada anterior, o
  e-mail de exemplo dizia que o atendimento "resolve os pedidos sem fila", e o juiz o reprovou por tom (o tom pedia
  não prometer prazo). O exemplo foi reescrito sem essa promessa. As cinco rodadas reais somaram US$ 0,0033.
- A ligação do juiz com o envio (a lista de revisão no lote, o alerta na resposta por evento e o verificador de
  estilo antes do juiz) fica para quando o redator e a caixa da venda existirem.
- As provas `--sonnet` e `--lote` mandam as regras da copy de venda como bloco fixo (16/11/2026). O arquivo novo
  `contato/texto/copy_venda.md` reúne as regras da copy da página e dos vídeos das Câmaras e os dois links reais da
  página, e serve também ao redator.
- `contato.__version__` passa a 0.5.0.

## v0.4.0, 16/11/2026

- Leva para uma etiqueta o que entrou na main desde a v0.3.0: o gateway de modelo da tarefa 3, com as duas Lambdas e
  a prova real do Haiku, do Sonnet e do lote pelo mesmo comando, o preço de disputa, o filtro da Receita no Glue e o
  padrão de desenvolvimento da Bring Data. Os itens abaixo contam cada passo.
- `contato.__version__` passa a 0.4.0.
- A prova do Sonnet e do lote entra em `python -m contato.modelo provar venda` (16/11/2026). `--sonnet` faz a chamada
  normal ao Sonnet (`escrever_resposta`), `--lote` submete um lote de um pedido (`escrever_abordagem`) e espera até
  `--espera` minutos (30 por padrão) que ele termine, e `--lote --lote-id <id>` retoma a espera de um lote já
  submetido, sem submeter outro. Nas duas, a linha de runs é conferida contra a resposta (estado, modelo, lote, tokens
  e custo) e o custo é refeito pela tabela de `precos_modelo.json` sem passar por `custo_usd`. A saída é 0 com a
  conferência boa e o custo até US$ 0,10, 1 com diferença ou custo acima, e 2 para o lote que não terminou na espera.
  O script `analises/modelo_sonnet_lote_prova.py` sai, e os testes novos de `tests/test_modelo.py` usam a API
  simulada, sem chamada à Anthropic.
- O filtro da Receita ganha a versão em PySpark para o AWS Glue 6.0 (13/11/2026): `carga_mapa/receita_spark.py` filtra
  as 27 UFs numa passada e grava os mesmos arquivos, byte a byte, que `contato.fontes.receita.preparar`. Na varredura
  mensal, `carga_mapa/receita_nuvem.py` regrava os zips em pedaços UTF-8 no S3, chama o job e baixa o filtrado, e o
  `terraform/glue.tf` descreve o job, o papel e o grupo de log, sem nada criado na AWS. A prova com dado real
  (`analises/receita_spark_prova.py`, mês 2026-10) deu 324 arquivos iguais numa amostra de 31.163 linhas, com o Spark
  local a 785 MB de pico. `pyspark==4.1.1` entra em `requirements.txt`, e a CI ganha o Java 17.
- O preço de disputa entra em `contato/precos/` (13/11/2026). `planilha.py` lê as células de entrada da planilha de
  preço das Câmaras (a versão com a voz de 5 postos) e refaz as fórmulas dela: o piso de R$ 2 mil de lucro por mês
  (R$ 36.471,80 por ano), o menor valor vendável e o valor por dispensa. `praticados.py` coleta no PNCP os contratos
  de Câmaras parecidos com os seis sistemas, com preço final anual, órgão e porte do fornecedor, e classifica cada um
  pelas decisões de 13/11. `lance.py` dá a proposta inicial e o valor final mínimo sigiloso do lance automático (IN
  SEGES/ME 67/2021, art. 9º), nunca abaixo do piso, com marca quando o mínimo fica abaixo do primeiro quartil do
  praticado, acima do estimado do órgão ou sem espaço para lance. Nenhuma peça entra em plataforma de disputa.
- O padrão de desenvolvimento da Bring Data entra no contato (13/11/2026), descrito em `CLAUDE.md`: sala por frente
  a partir do `origin/main` (`scripts/feature-start.sh`), fechamento num comando com commit automático, lint, suíte,
  PR, CI e squash merge (`scripts/feature-finish.sh`), faxina das salas (`scripts/worktree-janitor.sh`), a trava do
  push na main e do push forçado (`.githooks/pre-push`), os hooks do Claude Code da pasta principal e do commit
  pendente (`.claude/hooks/`), o Dependabot semanal e a regra de dado por formato no `.gitignore`.
- `analises/` guarda os 103 scripts de estudo das fontes e dos compradores da captação que estavam fora do git, na
  pasta de trabalho do Escritório, com o índice em `analises/README.md`.

- O job do Mac `com.bringdata.venda-batimento` sai (11/11/2026): a primeira batida do agendamento
  `contato-venda-batimento` gravou em `runs` às 06:50:24, e o plist vai para `launchd/desligados/`, que o
  `scripts/deploy.sh` não instala. O README, o runbook e a arquitetura dizem que o batimento roda na AWS.
- O teste do catálogo compara o endereço do cliente com o que o servidor vê numa conexão do próprio teste, em vez de
  127.0.0.1, porque na CI o Postgres roda no Docker e vê o cliente em 172.18.0.1.
- O catálogo lê o pg_catalog (tarefa 3, 10/11/2026): `db.tabelas` e `db.visoes` passam do information_schema para o
  `pg_class`, porque o information_schema esconde do `contato_lambda` as tabelas sem privilégio, e a operação `catalogo`
  da Lambda banco via 1 de 15 tabelas no RDS. Nenhum privilégio novo foi dado ao usuário restrito.
- A Lambda banco ganha a operação `batimento`, chamada pelo agendamento `contato-venda-batimento` às 06:50 de Brasília. Ela
  grava em `runs` uma linha do job `vazio`, a mesma série do launchd que a visão `heartbeat` lê, e respeita a pausa.
- O gateway de modelo (tarefa 3, 4.6 do roadmap): `contato/modelo.py` é a porta única até a Anthropic. A tarefa escolhe o
  modelo (`claude-haiku-5-5` classifica, casa, lê página e julga, `claude-sonnet-5-5` escreve), o bloco fixo vai com cache,
  a abordagem vai em lote, e cada chamada grava modelo, tokens, lote e custo em `runs`. `contato/precos_modelo.json` traz a
  tabela oficial conferida em 06/11/2026, com a fonte. O teto é `[modelo] teto_diario_usd` do TOML, e a venda fica sem ele
  pela decisão dele de 05/11, de medir antes. `python -m contato.modelo provar venda` faz a chamada real do aceite. O SDK
  `anthropic==2.6.0` entra em `requirements.txt`.

## v0.3.0, 05/11/2026

- Fecha a tarefa 2 da frente 2 (o banco do contato no Postgres), com o ramo `banco/postgres-fase1` (fusão 834da80) e o
  ramo `limpeza/roteiros-aws`. O banco é só Postgres, sem código de SQLite, e o da instância venda é o RDS PostgreSQL
  16.15 `contato-venda` em us-east-1, criado pelo `scripts/aws/criar_banco_rds.sh`. Os roteiros sem uso saem de
  `scripts/aws/`, e os itens abaixo contam cada passo.
- `contato.__version__` passa a 0.3.0.
- O banco passa de SQLite para Postgres, pelo desenho de 29/10 (`sistemas_gatilho_nuvem_2026-10-29.md`) e pela decisão
  dele de 05/11 (tarefa 2 da frente 2, "faz"). `contato/db.py` abre pela URL do segredo `banco_url` (variável
  `CONTATO_<INSTANCIA>_BANCO_URL` ou Keychain `<instancia>.banco_url`), com psycopg 3.3.8 fixado em `requirements.txt`,
  trava consultiva `pg_advisory_xact_lock` por esquema em `db.escrever` (no lugar do `BEGIN IMMEDIATE`), `lock_timeout`
  de 30 s. Caminho de arquivo é recusado.
- A migração 0001 está no dialeto do Postgres: `IDENTITY BY DEFAULT`, `DOUBLE PRECISION`, regex no lugar do GLOB, as
  funções `contato_data_valida`, `contato_hora_valida` e `contato_hoje()` (o "hoje" de Brasília das consultas), gatilhos em
  plpgsql e visões com `date_trunc`. Nenhuma tabela, coluna ou chave mudou. As datas continuam texto com `-03:00`.
- Fase 2: os três `lastrowid` viram `RETURNING id`, o `julianday` vira `db.dias_entre` em Python (ou `EXTRACT(EPOCH ...)`
  na consulta 17), `python -m contato.nao_contatar` abre o Postgres só para leitura (`db.conectar_leitura`), a pausa da
  instância sai do arquivo `PAUSADO` e entra em `meta` (`python -m contato.db pausar` e `retomar`), e `caminhos.banco` sai
  dos TOMLs. O upsert do `dom_amm` qualifica a linha existente com `pessoa.`, como o Postgres exige no `DO UPDATE`.
- Testes: `scripts/postgres_teste.sh iniciar` sobe um postgresql@16 do Homebrew em 127.0.0.1:5499 sem senha, cada teste
  ganha um esquema novo (`novo_banco_url` em `tests/conftest.py`), e a CI sobe `postgres:16` como service container. A
  suíte passa de 704 para 711 testes. `docs/banco_de_dados.md` (seções 1, 2, 5, 6 e 7), o README e o runbook falam
  Postgres, com o SQLite citado só como histórico.
- Fase 3, pela decisão dele de 05/11 ("Sem código ambivalente entre SQLite e Postgrease, único código voltado para a
  arquitetura Postgrease"): o adaptador em estilo sqlite3 sai de `contato/db.py`. Todo SQL de `contato/` e `tests/` usa o
  marcador `%s` (228 trechos), `db.Conexao` é uma subclasse de `psycopg.Connection` (autocommit, `row_factory` `Linha`,
  `destino` sem senha e `in_transaction`), e saem `db.traduzir`, a classe `Cursor`, `executescript`, `set_trace_callback`
  e `total_changes` (os testes rastreiam o SQL pelo `cursor_factory` do psycopg e conferem o `xmin` das linhas). A guarda
  separa `conferir_destino` (URL ou conninfo do Postgres, caminho de arquivo é recusado) de `conferir_pasta` (perfil do
  navegador e logs no disco), `guarda.caminho_de` vira `destino_de` e `db.caminho_do_banco` vira `destino_do_banco`. O
  argumento `caminho=` de `db.conectar` sai. Comentários, a migração 0001, o README, o runbook, `docs/arquitetura.md` e
  `docs/banco_de_dados.md` falam só Postgres. A suíte fica em 711 testes (sai o teste do tradutor de `?`, entra o da
  pasta da outra instância), cobertura 94%.
- A 0001 está aplicada no banco da AWS desde 05/11/2026 às 15:33 (o RDS PostgreSQL 16.15 `contato-venda` em us-east-1,
  pela decisão dele das 15:16, "pode criar o RDS na Virgínia"), com as 15 tabelas e as 4 visões conferidas, e a URL está
  no Keychain `venda.banco_url`. A fusão deste ramo na main sai pela autorização dele da tarefa 2 (05/11: "E porque
  tenho que aceitar um merge na main se eu já autorizei?").
- Os roteiros das duas opções que ele escolheu em 05/11, por volta das 15:15, entraram no commit 322bb8f e saem nesta
  versão: `criar_banco_aurora.sh` (Aurora PostgreSQL Serverless v2 16.15 de 0 a 1 ACU, em sa-east-1),
  `criar_banco_lightsail.sh` (o banco gerenciado do Lightsail, plano micro, em sa-east-1) e as duas peças que só eles
  usavam, `_comum.sh` e `guardar_url_keychain.sh`. O banco ficou no RDS da Virgínia, e o `criar_banco_rds.sh` não
  depende de nenhum deles. O texto dos quatro continua no histórico do git, no commit 322bb8f.
- `scripts/aws/criar_banco_rds.sh`: o roteiro que criou o banco em 05/11/2026 às 15:25, o RDS PostgreSQL 16.15 em
  us-east-1 (db.t4g.micro, uma zona, 20 GB gp3 sem autoscaling, acesso público com a porta 5432 só para o IP da casa no
  grupo `contato-venda-db`, criptografia, proteção contra exclusão, sem Performance Insights e sem monitoramento
  avançado). O backup automático ficou em 1 dia porque o plano gratuito recusou 7 (FreeTierRestrictionError), e sobe
  para 7 na troca de plano. A senha mestre nasce no roteiro, vai à AWS pela entrada padrão e ao Keychain pelo
  `security -i`, e nunca é impressa. Custo: US$ 17,63 por mês, pago pelos créditos até 02/05/2027. Cada passo pula o
  que já existe, então o roteiro roda de novo sem estragar nada.

## v0.2.1, 05/11/2026

- Entra na main, pela branch `integracao/amm-2026-11-05`, o sexto ramo de 02/11, `captura/amm`: o leitor do Diário
  Oficial dos Municípios da AMM (`contato/fontes/dom_amm.py`, que coleta as matérias desde uma data e grava os
  secretários municipais em pessoa) e a fonte `dom_amm` no job `contato/jobs/carga_fontes.py`, com o argumento
  `--desde` (3.2). O conflito em `carga_fontes.py` que deixou o ramo fora da v0.2.0 foi resolvido com a main inteira e
  a fonte `dom_amm` somada do jeito que o ramo a registra. Aceite dele em 05/11/2026.
- `tests/test_dom_amm.py`: 71 testes com as fixturas de `tests/fixtures/amm/`, sem rede. A main passa de 633 para 704
  testes, cobertura 93,98%.
- `contato.__version__` passa a 0.2.1.

## v0.2.0, 04/11/2026

- Entram na main, pela branch `integracao/ramos-2026-11-04`, cinco dos seis ramos de 02/11: `captura/pncp-assinatura`
  (`contato/fontes/pncp_assinatura.py` e o job `carga_pncp_assinatura`, 3.3), `captura/portal`
  (`contato/fontes/portal_prefeitura.py` e o job `carga_portal_prefeitura`, 3.4), `abordagem/porta`
  (`contato/jobs/levantamento.py` e `envio.recusa`, 3.6), `envio/idempotencia` (`envio.enviando_velhos` e
  `envio.reconciliar`, 3.7) e `conta/login` (seção de 29/10 abaixo).
- `captura/amm` fica fora desta tag: o ramo e a main (pull request 2) escreveram `contato/jobs/carga_fontes.py` de
  jeitos diferentes, e o conflito espera resolução no ramo.
- As seções "Sem tag" de 29/10 e de 23/10, abaixo, fazem parte desta tag.
- `contato.__version__` passa a 0.2.0.

## Sem tag, 29/10/2026 (branch captura/fase0)

- Roadmap 2.4, a fase 0 do método de busca de contatos: `contato/fontes/` (`comum`, `ibge`, `receita`, `tse`, `sapl`)
  e o job `contato/jobs/carga_fontes.py`, que grava municípios, órgãos, pessoas e portas nas duas instâncias, sem rede
  e sem duplicar. A venda carrega prefeito, vice, vereador e os órgãos da Receita. O partido carrega vereador,
  suplente e não eleito, e nenhum órgão. A filiação partidária não é gravada.
- O esquema não muda. Entram `tests/conftest.py` (dados sintéticos das quatro fontes) e seis arquivos de teste novos.

## Sem tag, 29/10/2026 (branch conta/login)

- Entra `contato/conta/login.py`, que as peças do Instagram, do WhatsApp e do partido chamam:
  `python -m contato.conta.login --instancia venda --canal instagram --com-tela` abre o Chromium do
  Playwright com tela no perfil `perfil_navegador` do TOML, na página de login, espera a janela fechar
  e confere a sessão sem tela. `--confere` faz só a conferência sem tela. Os dois saem 0 logada, 1
  deslogada, 3 recusado pela guarda (instância, perfil ou pasta do log) e 4 com erro do Playwright.
  A senha e o código nunca passam pelo programa, a conferência lê só o nome do cookie de sessão, o
  endereço e um elemento da página logada, e o log diz só hora, instância, conta e resultado.
- Antes de abrir o perfil, o comando grava `credentials_enable_service` e
  `profile.password_manager_enabled` falsos no `Default/Preferences`, mesclando o JSON que existir,
  para o Chromium não oferecer guardar a senha no `Login Data`. A conferência sem tela do WhatsApp
  troca `HeadlessChrome` por `Chrome` no user agent.
- `requirements.txt` fixa `playwright==1.62.0` (com `greenlet`, `pyee` e `typing_extensions`), a
  versão instalada no Python 3.11.6 do pyenv. O Chromium se instala com `python -m playwright install chromium`.
- `tests/test_conta_login.py`: 33 testes com um Playwright falso, sem navegador e sem rede.

## Sem tag, 23/10/2026 (branch banco-revisao-2026-10-23)

- O banco é refeito: das 37 tabelas ficam 15, mais 4 visões (`destino`, `heartbeat`,
  `calendario_cidade`, `gargalo`). A 0001 nova substitui a 0001 e a 0002 antigas, guardadas em
  `docs/revisao_banco/arquivo/`. O antes e depois está em `docs/revisao_banco/03_o_que_mudou.md`.
- `docs/banco_de_dados.md` descreve cada tabela, coluna e visão, com exemplo e consultas, e
  `tests/test_documentacao_banco.py` falha quando o documento e o esquema divergem.
- `contato/nao_contatar.py` entra, e `envio.registrar` recebe `porta_id` e recusa a porta barrada.
- `runs` perde `instancia`, `heartbeat` vira visão, e o `db.py` recusa banco do esquema antigo.
- Conserto da tarde (23/10): `oportunidade` passa a ser por órgão e produto (catálogo
  `instancias/produtos.toml`), a chave de envio do passo `resposta` leva o número da resposta, entram
  `interacao_instagram` e `seguidores_dia` (17 tabelas), o perfil lido (`porta.bio`, `link_externo`,
  `cidade_lida`), `orgao.site`, `portal_url`, `portal_fornecedor` e `horario_atendimento`, o Message-ID e o
  remetente da resposta, o gatilho que apaga a resposta solta da pessoa apagada, `mensagem.run_id`, o fuso
  fixo em -03:00 (`db.agora_iso`), `contato/instagram.py` e o comando `python -m contato.nao_contatar`.
- Ajuste final (23/10, depois das duas conferências): endereço normalizado por CHECK em `porta` e
  `resposta`, horas em -03:00 e datas válidas por CHECK, `idx_pessoa_fonte`, `idx_conta_unica`, os
  gatilhos que prendem a resposta à porta da mensagem, `envio.marcar_enviando` e `marcar_enviada` com
  a conferência repetida, a linha legal e a conta no `registrar`, `nao_contatar.apagar_pessoa`,
  `conferir` e o telefone normalizado, `contato/oportunidade.py`, SAVEPOINT no `db.escrever` e 144
  testes. A lista dos 41 pontos está em `docs/revisao_banco/04_conferencia.md`, seção 7.

## v0.1.0, 22/10/2026

- A guarda de instância sai do `db.py` para `contato/guarda.py`, com linha de comando (roadmap 1.4).
- Entram o molde de job `contato/jobs/base.py` (guarda, PAUSADO, `runs`, `heartbeat`), a rodada vazia
  `contato/jobs/vazio.py`, `contato/heartbeat.py` e o portão `contato/limite.py`, que consulta
  `python3 ~/.claude/limite/limite.py status` antes de qualquer chamada de modelo (1.4).
- O prefixo do launchd vira `com.bringdata.<instancia>` nos dois TOMLs (1.4).
- A migração roda declaração por declaração dentro do `BEGIN IMMEDIATE` e relê a versão sob a trava, e
  o WAL tenta de novo quando colide: dois processos abrindo o banco novo juntos aplicam cada migração
  uma vez só. Entra `scripts/rodada.sh` (trava por pasta, limite de tempo, log) (1.5).
- `contato/segredos.py` lê o ambiente e o Keychain, com `conferir` que nunca imprime o valor (1.6).
- `requirements.txt` sai do `pip freeze` do dia, tudo com `==` (Python 3.11.6 do pyenv), e o
  `scripts/deploy.sh <tag> [venda|partido]` instala a tag: recusa clone com mudança não commitada, nome
  que não é tag e tag cujo `__version__` diz outra versão, e depois faz checkout, pip install,
  migrações e recarrega os plists de `launchd/` (1.7).
- `launchd/com.bringdata.venda-batimento.plist`: a rodada vazia da venda às 06:50, todo dia. O plist
  chama o lançador do empregabilidade, porque o `/bin/bash` direto leva `Operation not permitted` na
  Mesa (código 126, visto na primeira carga), e o `scripts/rodada.sh` lê o job e a instância de
  `CONTATO_JOB` e `CONTATO_INSTANCIA` quando os argumentos faltam e recusa nome de job com caminho (1.8).
- `contato/migrations/0002_contato.sql`: `pessoa.uf` obrigatório com duas letras, os índices dos jobs e as
  chaves únicas de `canal_pessoa` e `porta`, que deixam a captura rodar de novo sem duplicar (2.5).

## v0.0.1, 22/10/2026

Esqueleto de engenharia: pacote `contato` com configuração por instância, banco SQLite em WAL com
migração numerada (`0001_init.sql`, 35 tabelas do desenho mais `schema_version` e `meta`), chave de
envio única, testes, CI com grep de segredo, lint e cobertura mínima de 60%, `deploy.sh` e runbook
em esqueleto. Nenhum job envia nada.
