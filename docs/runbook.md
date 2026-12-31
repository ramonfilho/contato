# Runbook

Uma entrada por sintoma, com o comando e o tempo que leva (engenharia, seção 3.13). As entradas
marcadas "a escrever" ganham o comando no dia em que o job correspondente existir. Tempo sem
fonte é [estimativa].

## Pausar uma instância

Ele quer parar o partido e deixar a venda rodando, ou vai viajar. Grave a pausa em `identidade_do_banco_e_ponto_de_parada_de_cada_fonte` com
`python -m contato.db pausar venda "viagem ate 30/10"`. Todo job confere essa chave logo depois de abrir
o banco (`db.pausado`, no molde `contato/jobs/base.py`) e sai com código 0 sem gravar nada. Para voltar,
`python -m contato.db retomar venda`. Leva 10 segundos. Até 05/11/2026 a pausa era o arquivo `PAUSADO`
ao lado do arquivo SQLite.

## Rodar as migrações à mão

O esquema mudou numa tag nova, ou o banco é novo. Rode `python -m contato.db migrar venda`
(ou `partido`) com o venv ativo. O comando aplica só o que falta, cada migração na própria
transação, e imprime a versão e o número de tabelas. Leva menos de 5 segundos num banco vazio
[estimativa].

## Ler a versão do esquema

Rode `python -m contato.db versao venda`. Não altera nada.

## Trocar a tag, ou voltar para a anterior

Rode `scripts/deploy.sh v0.1.0 venda` para instalar uma versão, e o mesmo comando com a tag anterior
para voltar (sem o nome da instância, o script migra as duas). A `v0.0.1` não serve de volta: ela não
tem o `scripts/rodada.sh` nem o plist, o plist instalado ficaria chamando um script que não existe, e
o batimento pararia de gravar. O script recusa três coisas antes de mexer
em qualquer arquivo: clone com mudança não commitada, nome que não é tag, e tag cujo
`contato/__init__.py` diz outra versão (`historico_de_execucao_dos_programas_com_custo_e_erro.versao` grava `v<__version__>`, e tem que ser a tag).
Depois faz fetch, checkout da tag, pip install, as migrações de cada instância e recarrega os plists
de `launchd/` da instância em `~/Library/LaunchAgents/` (bootout e bootstrap). Nenhuma rodada dispara
na hora, a não ser com `--kickstart`. Tempo medido às 16h43 de 22/10/2026, com as dependências já
instaladas: 3 segundos com o fetch do GitHub e 1 segundo com `--sem-fetch`. O critério de aceite da 1.7
é menos de 2 minutos, e uma tag com dependência nova soma o tempo do pip.
O launchd roda o código que estiver no clone, e o deploy deixa o clone na tag (HEAD solto): para voltar
a trabalhar, `git checkout main`, sabendo que a rodada das 06:50 seguinte roda o que o clone tiver
nessa hora.

## O banco disse canceling statement due to lock timeout

Dois processos tentaram escrever ao mesmo tempo e o segundo esperou mais de 30 segundos pela trava
consultiva de `db.escrever` (`lock_timeout`). Veja se há dois jobs da mesma instância rodando com
`ps aux | grep contato`, e espere o primeiro terminar. Se nenhum está rodando, a pasta de trava da
rodada ficou para trás: `~/sistemas/venda/logs/.rodada_<job>.lock`, que o `scripts/rodada.sh` limpa
sozinho depois de 120 minutos, ou que você apaga com `rmdir`. Dois escritores juntos esperam a trava
consultiva do Postgres em vez de cair: `tests/test_migracoes.py` prova isso com processos de verdade.

## Conferir os segredos

Rode `python -m contato.segredos conferir venda`. A saída diz, para cada segredo do TOML, se o valor
viria do ambiente ou do Keychain, ou `AUSENTE` com o comando `security add-generic-password` para
gravar. Nunca imprime o valor. Sai 1 quando falta algum. Leva 2 segundos.

## O batimento não gravou

A visão `heartbeat` não mostra uma `ultima_ok` de hoje para o job `vazio` (ela é calculada das linhas de `historico_de_execucao_dos_programas_com_custo_e_erro`, então confira também `SELECT * FROM historico_de_execucao_dos_programas_com_custo_e_erro ORDER BY id DESC LIMIT 5`). Desde 11/11/2026 quem bate é a nuvem: o
agendamento `contato-venda-batimento` da AWS (EventBridge Scheduler, us-east-1, `cron(50 6 * * ? *)` no fuso
America/Sao_Paulo) chama a Lambda `contato-venda-banco` com `{"op":"batimento"}`. Confira o agendamento com
`aws scheduler get-schedule --name contato-venda-batimento --region us-east-1` (a linha `State`) e o log com
`aws logs filter-log-events --log-group-name /aws/lambda/contato-venda-banco --region us-east-1`, procurando o START
das 09:50 UTC e um `Traceback` ou `Task timed out` depois dele. Para gravar a rodada vazia agora, no Mac e em
primeiro plano, `bash scripts/rodada.sh vazio venda`. Leva 1 minuto.

O job do Mac `com.bringdata.venda-batimento` foi desligado em 11/11/2026 (`launchctl bootout`), e o plist ficou em
`launchd/desligados/`, que o `scripts/deploy.sh` não instala. O parágrafo abaixo vale para quando um plist voltar a
`launchd/`.

Se o `launchd_batimento.err.txt` diz `/bin/bash: .../scripts/rodada.sh: Operation not permitted` e o
`last exit code` é 126, o programa do plist é o `/bin/bash`, e o macOS nega a Mesa (onde o clone mora)
ao bash chamado direto pelo launchd. O plist tem que chamar o lançador
`~/Library/Application Support/linkedin-diario/linkedin-diario`, com a permissão da Mesa que ele
aprovou em 23/09, e passar o job e a instância em `CONTATO_JOB` e `CONTATO_INSTANCIA`, porque o
lançador repassa só o caminho do script. Foi o que aconteceu às 16:27 de 22/10 na primeira carga.

## O banco é do esquema antigo

O job sai com código 3 (RECUSADO) e o erro diz que o banco tem versão acima das migrações do código.
É o banco das 37 tabelas de antes de 23/10/2026 (versão 2, no `venda.db` do SQLite), aberto pelo código do
esquema novo, que na época tinha uma migração só. Desde a 0002 (16/11/2026) o código tem duas, e a recusa vale para
banco acima da versão 2. O dado não passa de um esquema para o outro. Pare os jobs (`python -m contato.db pausar venda`),
mova `venda.db`, `venda.db-wal` e `venda.db-shm` para `~/sistemas/backup/venda/` com a data no nome,
rode `python -m contato.db migrar venda` e depois `python -m contato.jobs.vazio --instancia venda`
para conferir. Para voltar ao código antigo (o `main` de antes da revisão), devolva o backup para
`~/sistemas/venda/venda.db`. O que mudou está em `docs/revisao_banco/03_o_que_mudou.md`. Leva 2 minutos.

O mesmo caminho vale para um banco criado entre a revisão da manhã de 23/10 e o conserto da tarde.
Ele está na versão 1, mas sem as colunas novas (`oportunidade.produto`, `mensagem.resposta_id`,
`resposta.referencia`, as tabelas do Instagram), porque a 0001 foi editada antes de existir dado. O
sinal é `no such column` ou `no such table` num job. O `venda.db` real foi recriado às 16h de 23/10
(backup em `~/sistemas/backup/venda/venda_antes_conserto_2026-10-23.db`).

## Rodar os testes

Com o venv ativo, `ruff check --select E9,F63,F7,F82 contato tests` e depois
`python -m pytest --cov=contato --cov-fail-under=60`. Os testes rodam sem rede e sem conta.
Leva uns 5 segundos [estimativa].

## Carregar as fontes públicas (fase 0)

Quando usar: a primeira carga de um estado, ou a atualização mensal do cadastro de CNPJ. O job não usa a rede, então
primeiro vêm os arquivos. Cada passo abaixo pode ser repetido, porque o download retoma o arquivo parcial e a carga
atualiza sem duplicar.

1- Confira que o banco já tem as cidades da UF na tabela `municipio` e a prefeitura de cada uma na tabela `orgao`
   (`SELECT count(*) FROM orgao o JOIN municipio m ON m.ibge = o.ibge WHERE o.tipo = 'prefeitura' AND m.uf = 'MG'`
   dá 853 em Minas). Desde 14/12/2026 nenhum comando baixa o IBGE nem o Siconfi: a carga da Receita lê o CNPJ de cada
   prefeitura na `orgao` e para com erro quando falta a de alguma cidade.
2- `python -m contato.fontes.tse baixar` (os candidatos e as redes sociais de 2024, uns 84 MB).
3- `python -m contato.fontes.receita baixar` com `CONTATO_RECEITA_COMPARTILHAMENTO` no ambiente (uns 7 GB em 21 zips).
   O servidor trava com conexões em paralelo: o módulo baixa um zip de cada vez. Se a conexão cair, rode de novo.
4- `python -m contato.fontes.receita filtrar --uf MG` (deixa em `receita/filtrado/` só os órgãos ativos do CNAE 8411600).
5- `python -m contato.fontes.sapl coletar --uf MG` (chama as 853 câmaras, e as que não responderem entram como
   `fora_do_ar`). Repita até `faltam` ser 0.
6- `python -m contato.jobs.carga_fontes --instancia venda --fonte todas --uf MG`, e o mesmo com `--instancia partido`.
   O TSE lê as duas eleições da UF, a municipal de 2024 e a geral de 2022. O presidente e o vice-presidente de 2022
   vêm com `--fonte tse --uf BR`, nas duas instâncias: a venda guarda os dois eleitos (v0.5.4), e o partido também o
   não eleito.

Para conferir, as contagens saem na tela de cada fonte e ficam em `identidade_do_banco_e_ponto_de_parada_de_cada_fonte` (`receita.orgaos_lidos`,
`tse_2024.candidatos_lidos`, `tse_2024.links_lidos`, `tse_2022.candidatos_lidos`,
`tse_2022.links_lidos`, `sapl.vereadores_lidos`). O que o TSE
publica e não cabe numa porta (TikTok, YouTube, X, site próprio, link de compartilhamento do Facebook, `wa.me/qr`) é
contado e não gravado. A filiação partidária não é gravada em nenhuma instância.

## Restaurar o backup

A escrever junto com o job de backup (engenharia 3.6). No Postgres a cópia é
`pg_dump "$CONTATO_VENDA_BANCO_URL" -Fc -f ~/sistemas/backup/venda/<data>.dump` (o RDS da AWS guarda
também o backup automático diário, por 7 dias desde 11/12/2026), e restaurar é pausar a instância
(`python -m contato.db pausar venda
"restauracao"`), rodar `pg_restore --clean -d "$CONTATO_VENDA_BANCO_URL" <arquivo>` e conferir com
`python -m contato.db versao venda`. Até 05/11/2026 a cópia era o `.backup` do `sqlite3`.

## Logar uma conta no navegador

A conta de Instagram ou o WhatsApp Web de uma instância precisa de login (a primeira vez, ou depois
de o site derrubar a sessão). Quem roda é o Ramon, no Terminal dele, com o venv ativo, porque o
comando abre uma janela na frente da tela e fica parado até ela fechar. Nenhuma sessão nem job roda o
`--com-tela`. O comando é
`python -m contato.conta.login --instancia venda --canal instagram --com-tela` (ou `--canal whatsapp`,
ou `--instancia partido`). Abre uma janela do Chromium do Playwright no perfil da instância
(`~/.config/venda/playwright` na venda, `~/.config/dcmg/playwright` no partido), na página de login. Ele
digita a senha e o código no site, ou lê o QR no caso do WhatsApp, e fecha a janela. O comando então
confere a sessão sem tela e imprime a linha do log, com `resultado=login_logado` (sai 0) ou
`resultado=login_deslogado` (sai 1). A senha e o código nunca passam pelo programa, e o gerenciador de
senhas do Chromium fica desligado no `Default/Preferences` do perfil, então o navegador não oferece
guardar a senha. Sem o Chromium do Playwright, o erro diz `Executable doesn't exist`, o log leva
`resultado=erro` e o comando sai 4: rode `python -m playwright install chromium` uma vez. A guarda de
instância recusa o perfil ou a pasta do log que cite a outra instância, e aí o comando sai 3 sem abrir
o navegador.
O perfil é uma pasta que só um processo abre por vez, e por isso o login não roda junto com um job que
use o mesmo perfil. Leva 5 minutos [estimativa], quase tudo digitando o código.

## Conferir se a conta continua logada

Rode `python -m contato.conta.login --instancia venda --canal instagram --confere`. Abre o mesmo
perfil sem tela e sai 0 quando a sessão continua logada, 1 quando caiu ou quando o perfil não existe
(`confere_deslogado` ou `confere_sem_perfil` na linha do log), 3 quando a guarda recusa a instância e
4 quando o Playwright falha. Não imprime cookie nem token. No WhatsApp, a conferência troca
`HeadlessChrome` por `Chrome` no user agent, porque o WhatsApp Web costuma recusar o navegador sem tela
que se apresenta assim. Isso só se confirma no primeiro login real: se o `--confere` do WhatsApp sair 1
logo depois de um `--com-tela` em que a lista de conversas apareceu, o problema é o navegador sem tela, e
não o vínculo. O log de todas as chamadas fica em `~/sistemas/venda/logs/login_<data>.log`. Leva menos de 1 minuto
[estimativa].

## O WhatsApp Web perdeu o vínculo

A escrever junto com o remetente do WhatsApp. O sinal é o estado `falhou` com `classe_erro`
permanente em `mensagem` e uma linha em `bloqueio`. O vínculo novo é peça dele (QR na tela), com
`python -m contato.conta.login --instancia venda --canal whatsapp --com-tela`.

## O Instagram pediu código

A escrever junto com o remetente do Instagram. O job pausa a conta em `conta_envio` por 48
horas e escreve a linha BLOQUEIO para a gestora. O código é peça dele, na janela que
`python -m contato.conta.login --instancia venda --canal instagram --com-tela` abre.

## A fila travou

A escrever junto com o laço de tentativa. O sinal é `mensagem` no estado `fila` com `agendada_para` no passado e
`tentativas` abaixo de 3 sem mudar entre duas rodadas.

## Ler o log de uma rodada

A escrever junto com o log estruturado (engenharia 3.5). O caminho será
`logs/<instancia>/<job>/<aaaa-mm-dd>.jsonl`, uma linha JSON por evento, e a tabela `historico_de_execucao_dos_programas_com_custo_e_erro` tem o
resumo de cada rodada.

## Rodar uma rodada à mão

Em primeiro plano, com o venv ativo: `python -m contato.jobs.<nome> --instancia venda` (hoje só
`vazio`). Pelo mesmo caminho do launchd, com trava, limite de tempo e log:
`bash scripts/rodada.sh vazio venda`. Com a pausa gravada em `identidade_do_banco_e_ponto_de_parada_de_cada_fonte` (`python -m contato.db pausar`), o job imprime o
motivo e sai com código 0 sem gravar nada. Código 3 é a guarda recusando a instância (o motivo sai em
stderr), e código 1 é o corpo do job falhando, com o traceback inteiro em `historico_de_execucao_dos_programas_com_custo_e_erro.erro`.

## Rodar o fluxo diário de novo, à mão

O fluxo `carga-mapa-diario` (Airflow sem servidor, conta 205138673153, us-east-1) roda sozinho todo dia. Para rodar de
novo depois de uma falha, o comando é um só, e ele sobe as 11 tarefas na ordem do `carga_mapa/fluxos/carga_diaria.yaml.tftpl`:

```
aws mwaa-serverless start-workflow-run --profile ramon-admin --region us-east-1 --workflow-arn "$(aws mwaa-serverless list-workflows --profile ramon-admin --region us-east-1 --query "Workflows[?Name=='carga-mapa-diario'].WorkflowArn" --output text)"
```

O perfil `agentes` só lê o fluxo (`airflow-serverless:Get*` e `List*`, em `infra/github/agentes.tf`) e não dispara, então
o comando roda com o login de administrador. Para acompanhar, com o perfil `agentes`:
`aws mwaa-serverless list-workflow-runs --workflow-arn <ARN> --profile agentes --region us-east-1`. A carga é
idempotente (cada fonte grava com `ON CONFLICT`), então rodar duas vezes no mesmo dia não duplica linha.

Nenhum fluxo baixa a tabela de municípios do IBGE nem o arquivo do Siconfi desde 14/12/2026: a tarefa `ibge` saiu do
fluxo diário, e o código do download foi apagado. As tarefas do SAPL leem os nomes dos municípios na tabela
`municipio` do banco, e a carga mensal da Receita (`python -m carga_mapa.fontes receita`) lê o CNPJ de cada prefeitura
na tabela `orgao`, que tem as 5.570. A tabela `municipio` fica como está, com 5.571 cidades (Fernando de Noronha é
distrito estadual e não tem prefeitura). Cidade nova, mudança de nome e troca de CNPJ de prefeitura não entram mais
sozinhas: entram por uma mudança feita no banco com o login de administrador. Quando a carga da Receita parar com
"sem prefeitura no cadastro" ou "com mais de uma prefeitura no cadastro", o erro traz o código e o nome das
cidades, e a correção é na linha da `orgao` de cada uma.

## O leitor das assinaturas deixou janelas para a próxima rodada

Quando usar: o resumo da tarefa `carga_pncp_assinatura` (grupo de log `/ecs/carga-mapa-fontes`, a linha que começa com
`[carga_pncp_assinatura] venda`) saiu com `janelas_para_a_proxima` maior que 0, ou com `portal_recusou` verdadeiro.

Desde 14/12/2026 quem avisa é o e-mail do contêiner que parou com erro (regra `tarefa_parou_com_erro`, tópico
`carga-mapa-alerta`, os dois já existiam). Nesses dois casos o job grava tudo, escreve o resumo, fecha a linha do
histórico como `ok` e só então sai com o código 75. O e-mail traz o comando `contato.jobs.carga_pncp_assinatura` e a
linha "Código de saída: 75". O código 1 continua sendo o job que caiu com exceção, e o 3 a recusa da guarda do banco.
No log, a linha `[carga_pncp_assinatura] venda: saída 75` vem logo depois do resumo e diz quantas janelas ficaram.

O que acontece depois do código 75, pelo que o fluxo diário declara (`retries: 0`):

1- A tarefa não tem nova tentativa: depois de uma recusa a leitura não volta ao Portal, e as janelas que ficaram
   esperam a carga seguinte.
2- A execução do fluxo aparece como falha no dia da recusa, com 2 e-mails: o do contêiner e o da regra `fluxo_falhou`.
   O dbt e as outras tarefas não dependem do leitor e rodam do mesmo jeito.

O que cada campo diz:

1- `janelas_para_a_proxima`: quantas janelas da consulta das compras não foram lidas nesta rodada. Elas ficam gravadas
   e a rodada seguinte começa por elas. Entram a janela de 1 dia que caiu nas 3 tentativas (`janelas_perdidas`), as
   janelas que faltavam quando o Portal recusou um pedido e as que o teto de tempo não deixou pedir (`parou_no_teto`).
2- `portal_recusou` e `recusas`: o Portal respondeu HTTP 403 ou 429, ou mandou uma página no lugar do JSON. O leitor
   para no primeiro pedido recusado e não tenta de novo, então `recusas` é 0 ou 1. O código da recusa aparece em
   `erros_de_rede` (por exemplo `recusa HTTP 429`), e o `portal_pediu_espera` traz o cabeçalho Retry-After quando vem.
3- `prefeituras_para_a_proxima`: as prefeituras com compra lida que ficaram sem leitura do edital, pelo teto ou pela
   recusa.
4- `pausa_da_consulta_s` e `pausa_da_proxima_consulta_s`: a pausa entre dois pedidos da consulta, nesta rodada e na
   seguinte. Ela começa em 1 s, dobra a cada rodada com recusa na consulta, até 8 s, e não cai sozinha.

Não há o que rodar à mão: a nova tentativa da tarefa e a rodada do dia seguinte leem primeiro o que ficou. O que conferir é se o número cai. Para ver
as janelas pendentes e a pausa, pela consulta de leitura da seção "Fazer uma consulta de leitura na base":

```
SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = 'pncp_assinatura.consulta'
```

A linha traz o dia da rodada, a pausa da seguinte e a lista das janelas (início, fim e modalidade). Se
`janelas_para_a_proxima` ficar acima de 0 por vários dias seguidos com a pausa já em 8 s, o Portal está recusando o
endereço de saída da nuvem ou o horário, e insistir mais não resolve: a saída é mudar a hora da tarefa ou baixar o
`--dias` da consulta, com decisão de quem cuida do sistema. Para voltar a pausa a 1 s depois de um dia ruim, a linha
é regravada com `pausa_s` 1.0 por uma mudança de banco, e não à mão.

## O leitor lento dos contratos antigos: ligar, desligar e conferir

O que é: a função `carga-mapa-leitor-lento-contratos` (`carga_mapa/leitor_lento.py`) lê a lista de contratos do Portal
de 01/01/2022 até a véspera da janela de 365 dias do leitor de 15 minutos, uma rodada por hora, um dia por vez.

1- Ligar e desligar: a chave é a variável `leitor_lento_contratos_ligado`, em `carga_mapa/terraform/variables.tf`. Uma
   PR põe `false`, e a publicação para o relógio e faz a função recusar a rodada, mesmo chamada à mão. O ponto de
   parada continua no S3, então religar faz a leitura continuar de onde parou.
2- O ritmo muda por PR nas variáveis `paginas_leitor_lento_contratos` (20 páginas por rodada),
   `horario_leitor_lento_contratos` (uma rodada por hora) e `horas_paradas_leitor_lento_contratos` (`6-12`, a faixa de
   Brasília em que ele não pede).
3- O resumo de cada rodada é a linha do log que começa com `{"leitor_lento": "contrato"`, no grupo
   `/aws/lambda/carga-mapa-leitor-lento-contratos`:

```bash
aws logs filter-log-events --profile agentes --region us-east-1 \
  --log-group-name /aws/lambda/carga-mapa-leitor-lento-contratos \
  --filter-pattern '"leitor_lento"' --limit 5 --query 'events[].message' --output text
```

O que cada campo diz:

| Campo | O que é |
|---|---|
| `dias_lidos` e `paginas` | Quantos dias a rodada fechou e quantas páginas ela leu |
| `contratos_gravados` | Quantas linhas a rodada mandou à tabela `publicacao` |
| `dias_que_faltam` e `dias_do_periodo` | Quantos dias ainda faltam, de quantos o período tem |
| `recusas` e `recusas_no_total` | As recusas do Portal na rodada e desde o começo |
| `parou_por` | O motivo da parada: a recusa, a vez de outro leitor, a hora parada, o teto de páginas ou o fim do tempo |
| `dia_em_leitura` e `pagina` | Onde a rodada seguinte recomeça |
| `pausa_s` e `descansa_ate` | A pausa entre pedidos depois das recusas, e até quando ele pula rodadas |
| `esperas_pela_vez` | Quantas vezes ele esperou 20 segundos por outro leitor |
| `terminou` | Verdadeiro quando o período acabou e ele não pede mais |

4- O ponto de parada é o objeto `estado/pncp_leitor_lento_contratos.json` do balde da carga. A vez do Portal são três
   objetos em `estado/portal_em_uso/`: `leitor_de_15_minutos.json`, `pregao_concorrencia_inexigibilidade.json` e
   `leitor_lento_contratos.json`. Cada um traz `comecou` e `terminou`, a hora de Brasília em que a última rodada
   daquele leitor começou e terminou. O leitor lento lê os dois primeiros antes de cada pedido e grava o terceiro, que
   nenhum outro leitor lê. Sem conflito, o intervalo entre `comecou` e `terminou` do leitor lento não cruza o dos
   outros dois. O arquivo guarda só a última rodada, e a prova que fica é a linha do log de cada leitor.
5- A contagem do que entrou sai pela consulta de leitura (seção "Fazer uma consulta de leitura na base"):

```bash
aws lambda invoke --profile agentes --region us-east-1 --function-name contato-venda-banco \
  --cli-binary-format raw-in-base64-out \
  --payload '{"op": "consulta.ler", "sql": "SELECT substr(publicada_em, 1, 4) AS ano, count(*) AS contratos FROM publicacao WHERE fonte = \u0027pncp\u0027 AND etapa = \u0027contrato\u0027 AND publicada_em < \u00272025-12-10\u0027 GROUP BY 1 ORDER BY 1"}' \
  /tmp/consulta.json >/dev/null && cat /tmp/consulta.json
```

6- O grupo de log existe e está vazio, com a função rodando: o papel da função não escreve nesse grupo. A declaração
   `Log` da política dos leitores (`carga_mapa/terraform/laco.tf`) precisa ter a linha do grupo de cada função que
   usa o papel. Foi o que aconteceu na primeira rodada, em 14/12/2026, e o teste `tests/test_leitor_lento.py` segura
   isso desde então.
7- Recusa repetida: o leitor já espera sozinho (a pausa dobra e ele pula rodadas). Se o Portal recusar também os
   outros leitores, a chave do item 1 desliga o leitor lento sem perder o ponto de parada.
8- Quando `terminou` vier verdadeiro, uma PR põe `leitor_lento_contratos_ligado` em `false`, para o relógio parar de
   chamar a função vazia.

## Um item entrou na lista dos recusados

O alarme ou o aviso da rodada diz "foi para a lista dos recusados". O portal recusou o mesmo item em dois dias, a fila seguiu nos outros, e ele volta sozinho em 7 dias.

1- Ver a lista das compras: `{"op": "recusas_do_portal.lista"}` na função `carga-mapa-compras-banco`. Cada item vem com a fila, quantas vezes, quando e por quê.
2- Pôr o item na próxima rodada, sem esperar os 7 dias: `{"op": "recusas_do_portal.guardar", "fila": "<fila>", "item": "<chave_do_item>", "marca": null}`.
3- Nos contratos perto do fim e nas compras abertas, a lista sai no campo `recusados` do registro da função `carga-mapa-conferencia-prorrogacao`.

## Mudar o teto do dia

Edite `teto_dia_frios` em `instancias/venda.toml`, abra um pull request e instale a tag nova
com o `deploy.sh`. Nenhum número de teto muda sem ordem dele.

## Publicar e conferir a publicação

A publicação sai sozinha pelo GitHub a cada commit que entra na `main` (`.github/workflows/publica.yml`). O workflow
assume o papel `github-publica-captacao` pelo vínculo de confiança com a AWS, sem senha nem chave guardada. No Mac
quem publica é o roteiro da fila, que confere o veredito e a medida de cada pacote do lote e chama o `scripts/publica.py`:

```bash
bash /Users/ramonmoreira/Desktop/empregabilidade/estrategia/escritorio_2026-10/dados/roda_lote_fila.sh <lote anterior> <este lote> <número da PR> <pasta da sala>
```

Desde 24/12/2026 o `scripts/publica.py` chamado direto não publica e diz isso. A exceção é a conferência de uma PR que já entrou, que
não faz merge: `python3 scripts/publica.py <número da PR> --sem-merge`. É com ela que se retoma a publicação interrompida depois do merge.

A descrição da PR precisa da linha `Item do checklist: <link do cartão> | <nome exato do item>`, ou `Item do checklist: nenhum`. Sem ela o comando não começa e diz o que falta. Antes da AWS e do merge ele também lê o cartão no quadro (só leitura) e para quando o item não existe com esse nome, mostrando os nomes parecidos do cartão.

Nenhum passo desse comando pede login. O perfil padrão é o `agentes` (o usuário `agentes-captacao`), que lê a chave
no Keychain do Mac a cada comando e por isso não vence. O login do administrador (o perfil `ramon-admin`) vence em 12
horas e saiu do programa em 11/12/2026, depois de parar a conferência da PR 76.

| Passo | Quem faz | Pede login no Mac? |
|---|---|---|
| CI verde, squash merge e espera da rodada de publicação | o `gh`, com a conta do GitHub já logada | não |
| Imagens, `terraform apply` e mudança de banco | o papel `github-publica-captacao`, dentro do GitHub | não |
| Linhas das tabelas antes e depois (operação `estado` da função `carga-mapa-migracao`, que só lê) | o perfil `agentes` | não |
| Primeira rodada do leitor depois da publicação (registro `/aws/lambda/carga-mapa-laco-pncp`) | o perfil `agentes` | não |
| Marca no quadro Gestão Empresarial o item da linha `Item do checklist:` da descrição da PR, depois da prova final (desde 22/12/2026) | o script do quadro, com a chave dele | não |

O programa saiu com 2: nenhum perfil respondeu. Rode `aws sts get-caller-identity --profile agentes`. Se ele falhar,
o Keychain do Mac está bloqueado ou o item `aws-agentes` sumiu, e `aws login` não resolve. Depois rode de novo com
`python3 scripts/publica.py <número da PR> --sem-merge`.

O login do administrador (`aws login --remote --profile ramon-admin`) só é preciso nestes casos, todos fora da
publicação do dia a dia:

1. Mudar o papel do GitHub, o provedor OIDC ou o bucket do estado (`infra/github`, que só roda no Mac).
2. Mudar a permissão do próprio usuário `agentes-captacao`, que não lê nem muda IAM.
3. Gravar de novo a URL do dono do banco na função da migração, quando a senha troca
   (`scripts/aws/segredo_migracao.sh`).
4. Aplicar no `carga_mapa/terraform` uma mudança que o papel do GitHub não alcança: rede, configuração de bucket
   ou de repositório de imagem, e os 6 recursos do `glue.tf` com `-target`.

Depois que o administrador aplicar os tetos de permissão uma vez (`infra/github/README.md`, seção "Os tetos"), os
casos 1 e 2 e a criação de bucket, tópico, repositório de imagem e job do caso 4 passam a sair por PR e
publicação. Continuam com o administrador: subir um teto, a rede, o banco por fora da função da migração, a senha
do dono do banco (caso 3) e declaração ou formulário que a AWS ou um fornecedor pede em nome da conta.

O que o perfil `agentes` lê desde 11/12/2026, quando a política `agentes-leitura-da-carga` (PR 80,
`infra/github/agentes.tf`) foi aplicada no usuário `agentes-captacao`: os atributos e as inscrições do tópico
`carga-mapa-alerta` (SNS), a definição de tarefa, os clusters e as tarefas do ECS, as imagens e os repositórios do
ECR, as regras do EventBridge, o job `carga-mapa-receita` e as execuções dele no Glue, os fluxos do Airflow e as
métricas do CloudWatch. O teste de 11/12/2026 leu, às 18:39, a definição de tarefa `carga-mapa-fontes`, as imagens
do repositório, a inscrição do tópico e as regras de evento, e, às 19:27, o job do Glue, os fluxos do Airflow e as
métricas. O que ele continua sem ler é a lista das políticas do próprio usuário no IAM (`iam:ListUserPolicies`),
que a política antiga dele nega. A conferência da publicação não usa nenhuma dessas leituras.

### Emergência: voltar atrás sem o roteiro

Este caminho existe para quando o que está no ar quebrou e não dá para esperar a conferência de um lote. Ele publica sem o roteiro, então
serve para voltar atrás, e não para subir pacote novo.

1. Abra a PR que desfaz a última publicação: `git revert <commit na main>` numa sala nova, com a linha `Item do checklist: nenhum` na descrição.
   Se der tempo, espere a CI ficar verde.
2. Faça o merge pelo GitHub, no botão ou com `gh pr merge <número da PR> --squash`. O `publica.yml` publica sozinho todo commit que entra na `main`,
   em 6 a 9 minutos. A `main` exige os testes verdes, que levam uns 11 minutos, e recusa o merge antes disso. Para juntar sem esperar, o
   administrador do repositório acrescenta `--admin`: `gh pr merge <número da PR> --squash --admin`.
3. Confira com `python3 scripts/publica.py <número da PR> --sem-merge`.
4. Escreva no registro das publicações que o roteiro foi pulado, e por quê. O próximo lote pede o registro do lote anterior com `saida 0`, ou com
   `saida 4` quando só falta a leitura que espera um portal de fora voltar (`scripts/pendencia_de_portal.py`), então ele
   recebe o número do último lote que deu certo.

A volta atrás não desfaz mudança de banco. Quando a publicação que quebrou trouxe migração, leia antes a migração de volta dela.

A volta atrás também não apaga recurso da nuvem. Quando a publicação que quebrou criou recurso (função, papel, alarme, relógio ou limite de
repetição), o `git revert` inteiro pede para apagá-lo. A parada que impede apagar recurso (`scripts/aws/trava_destruicao.py`) reprova o plano
antes do apply, e nada vai ao ar. Nesse caso desfaça só o código, e deixe os blocos `.tf` como estão. O recurso parado se retira depois, num
pacote próprio.

## Fazer uma consulta de leitura na base

A função `contato-venda-banco` tem, desde 11/12/2026, a operação `consulta.ler`, que roda uma consulta de leitura
escrita na hora. Ela serve para a pergunta que nenhuma operação pronta responde (quantas publicações de um dia, quais
órgãos de um tipo), sem PR e sem abrir o banco pelo Mac. O agente chama com o perfil `agentes`, que não pede login:

```bash
aws lambda invoke --profile agentes --region us-east-1 --function-name contato-venda-banco \
  --cli-binary-format raw-in-base64-out \
  --payload '{"op": "consulta.ler", "sql": "SELECT etapa, count(*) AS linhas FROM publicacao GROUP BY etapa ORDER BY etapa"}' \
  /tmp/consulta.json >/dev/null && cat /tmp/consulta.json
```

A resposta é `{"ok": true, "op": "consulta.ler", "resultado": {...}}`. O `resultado` traz `colunas` (os nomes),
`linhas` (uma lista por linha, na ordem das colunas), `total`, `cortada` e `tabelas_lidas`. Data, hora e número
decimal chegam como texto.

O que a operação aceita e o que ela recusa (`contato/consulta_livre.py`):

| Regra | O que acontece quando a consulta foge dela |
|---|---|
| Um comando só, que comece por `SELECT` ou `WITH` | Recusada antes de chegar ao banco. Ponto e vírgula no meio do texto é recusado, mesmo dentro de aspas, e comentário (`--` ou `/*`) também |
| Só leitura | A transação é aberta como só de leitura e termina sempre em `ROLLBACK`. O Postgres recusa `INSERT`, `UPDATE` e `DELETE` escondidos num `WITH`, e o `SELECT ... INTO` |
| Limite de 10 segundos | O banco cancela a consulta, e a resposta vem com `"ok": false` e o texto `statement timeout`. A função inteira tem 15 segundos |
| Limite de 500 linhas | A resposta traz as 500 primeiras e `"cortada": true`. Para ver o resto, agregue (`count`, `GROUP BY`) ou pagine com `WHERE` numa coluna ordenada |
| Visão `destino` fora da consulta | Recusada quando a palavra `destino` aparece no texto, mesmo dentro de aspas. As tabelas `pessoa` e `forma_de_contato` (dado pessoal) entram na leitura desde 11/12/2026, por decisão do Ramon. O que vem delas (nome, telefone, e-mail) não vai para arquivo nem para relatório, só a contagem |
| Funções que rodam SQL montado, travam o banco ou mexem na sessão | Recusadas pelo nome: toda `pg_*` fora das de medida (`pg_total_relation_size`, `pg_size_pretty` e parecidas), `set_config`, `nextval`, as `*_to_xml`, `ts_stat` e `dblink` |

Exemplos de consulta recusada: `SELECT 1; DELETE FROM historico_de_execucao_dos_programas_com_custo_e_erro` (comando duplo) e `SELECT * FROM destino`
(visão fora da consulta). A `destino` mostra uma linha por canal de contato da tabela `forma_de_contato`, com a pessoa dona, o
órgão e a cidade ao lado, e continua fora até decisão do Ramon.

Consulta na `publicacao` inteira precisa de filtro numa coluna com índice. A tabela tem mais de 2,2 milhões de
linhas, e a consulta que varre todas elas passa dos 10 segundos: em 11/12/2026 um `SELECT count(*) FROM publicacao`
foi cancelado pelo limite, e a contagem por etapa do exemplo acima levou uns 7 segundos. As colunas com índice são
o par `fonte` e `chave_origem` (a chave da tabela), `fonte` com `chave_compra`, `fonte` com `etapa` e
`publicada_em`, `cnpj_orgao`, `ibge`, `vigencia_fim`, e `etapa` com `tipo`. A consulta que parte de uma tabela pequena
e chega à `publicacao` pela chave também cabe no limite. Esta, que parte das 4.197 linhas da `contrato_potencial`,
respondeu em menos de 2 segundos em 11/12/2026:

```sql
SELECT count(*) AS marcas, count(p.conferida_em) AS de_contrato_conferido
FROM contrato_potencial pp
JOIN publicacao p ON p.fonte = pp.fonte AND p.chave_origem = pp.chave_origem
```

A conferência do texto é uma lista de proibições, e por isso a barreira do próprio banco é o papel
`contato_consulta`: ele só tem `SELECT`, lê as 10 tabelas, não alcança a visão `destino`, e não tem login nem
senha. O usuário restrito da função (`contato_lambda`) é membro dele, e a transação da consulta troca para ele com
`SET LOCAL ROLE` antes de rodar qualquer coisa. O campo `papel` da resposta diz com qual dos dois a consulta rodou.
Enquanto o papel não existe no banco, a resposta traz `"papel": "contato_lambda"` e a consulta conta só com as travas
da tabela acima.

### O papel só de leitura é refeito a cada publicação

Quem cria o papel é o dono do banco, pela operação `papel_de_consulta` da função `carga-mapa-migracao`
(`carga_mapa/permissoes.py`, função `aplicar_consulta`). Desde 11/12/2026 a publicação chama essa operação no último
passo dela (`.github/workflows/publica.yml`, passo "papel só de leitura da consulta livre"), depois da migração e do
pacote novo da função do banco. Nenhum comando de administrador entra nesse caminho, porque o papel
`github-publica-captacao` já chama a função da migração desde 08/12/2026.

A resposta certa, que aparece no log e no resumo da rodada de publicação, traz `"ok": true`, `"membro":
"contato_lambda"`, a lista `leitura` com as 10 tabelas (`progresso_da_leitura_por_data_e_fonte`, `identidade_do_banco_e_ponto_de_parada_de_cada_fonte`, `municipio`, `orgao`, `pessoa`,
`forma_de_contato`, `publicacao`, `contrato_potencial`, `historico_de_execucao_dos_programas_com_custo_e_erro` e `schema_version`) e as 2 visões (`calendario_cidade` e
`heartbeat`) que o papel lê, e `"fora": ["destino"]`. O campo `criado` vem `true` só na publicação em que o papel
nasce. Cada publicação refaz as concessões do zero: a tabela nova entra na leitura, e a que passar a ser bloqueada
sai. A publicação fica vermelha quando a resposta vem com `"ok": false` ou quando a visão `destino` aparece na
leitura. Se o erro for `permission denied to create role`, o dono do banco (`contato_admin`) não pode criar papel, e
o papel precisa nascer pelo usuário mestre do RDS antes.

Para conferir depois, com o perfil `agentes`: a consulta `SELECT current_user AS papel` pela `consulta.ler` devolve
`contato_consulta` na linha e no campo `papel` da resposta.

## Pegar as dúvidas da classificação e devolver as respostas

A dúvida é o contrato que o modelo barato e o modelo forte leram e nenhum dos dois decidiu. Desde 14/12/2026 a pessoa
responde na planilha do Google "Dúvidas da classificação dos contratos". Todo dia, às 08:45 de Brasília, a rodada das
dúvidas atualiza a planilha e manda um e-mail curto com o link.

1. Abra o link do e-mail "Duvidas da classificacao: N para responder". A aba "Dúvidas abertas" tem uma linha por dúvida.
2. Na coluna "Sua classificação", escolha na lista: licença, módulo, serviço de pessoas, curso, coincidência, outro ou
   continua dúvida. Também dá para digitar o valor.
3. Na coluna "Motivo", escreva o motivo em poucas palavras.
4. Pronto. Não precisa salvar nem avisar ninguém.

Na rodada seguinte (08:45) a resposta entra no banco. A linha sai da aba "Dúvidas abertas" e passa para a aba
"Respondidas", com a data da gravação. "continua dúvida" também tira a linha da aba, e o órgão continua sinalizado
como dúvida na lista alvo. O valor que não é da lista não é gravado: a linha fica na aba, com o que foi digitado, e a
célula mostra um aviso. As outras colunas não são para mexer, e as colunas `id`, `versao_do_criterio` e `fonte` ficam
escondidas. Responder ao e-mail não grava nada.

Para gravar na hora, sem esperar as 08:45, chame a função só com a parte das dúvidas (nenhum pedido ao Portal):

```bash
aws lambda invoke --function-name carga-mapa-conferencia-prorrogacao --cli-binary-format raw-in-base64-out \
  --payload '{"op": "duvidas"}' /dev/stdout
```

O resumo traz o campo `planilha`, com as respostas gravadas, as linhas `fora_da_lista` e os `avisos`.

### A planilha não foi atualizada

O resumo da rodada diz o motivo no campo `planilha.avisos`, e nesse dia o e-mail não sai. A rodada não termina com erro
por causa da planilha: os lotes continuam saindo no bucket. As três causas:

1. "o parâmetro ... não foi lido": a chave da conta de serviço do Google ainda não está no cofre. O comando abaixo
   grava o arquivo da chave no parâmetro cifrado, sem mostrar a chave na tela, e imprime só o número da versão.

   ```bash
   aws ssm put-parameter --profile agentes --region us-east-1 \
     --name /contato/venda/google_planilhas_conta_de_servico --type SecureString --overwrite \
     --value "file://$HOME/.config/emprego_doc/credenciais/google_sheets_sa.json" \
     --no-cli-pager --query Version --output text
   ```

2. "recebeu o código 403": a planilha não está compartilhada com a conta de serviço. No botão Compartilhar da
   planilha, ponha o e-mail da conta de serviço (o campo `client_email` do arquivo da chave) como Editor.
3. "recebeu o código 404": o id da planilha está errado. Ele é a variável `planilha_das_duvidas` do Terraform
   (`carga_mapa/terraform/duvidas.tf`), o trecho entre `/d/` e `/edit` do link.

### Responder por arquivo (o caminho antigo, que continua aceito)

A rodada continua gravando as dúvidas em lotes no bucket e lendo arquivos de resposta. Este caminho serve para quem
responde com um modelo, e a pessoa da planilha não precisa dele.

1. Baixe o índice do dia e os lotes. O índice diz quantos lotes há, o texto do critério e a pasta das respostas.

   ```bash
   aws s3 cp s3://<bucket>/estado/duvidas_da_classificacao/abertas/INDICE.json .
   aws s3 cp --recursive s3://<bucket>/estado/duvidas_da_classificacao/abertas/dt=AAAA-MM-DD/ duvidas/
   ```

2. Responda cada linha do lote, seguindo o campo `como_responder` do índice. A resposta é um arquivo `.jsonl` com uma
   linha por dúvida, com o `id` e a `versao_do_criterio` copiados do lote.
3. Suba o arquivo para a pasta das respostas. O nome é livre, e o mesmo arquivo nunca é lido duas vezes.

   ```bash
   aws s3 cp respostas_AAAA-MM-DD.jsonl s3://<bucket>/estado/duvidas_da_classificacao/respostas/
   ```

4. Na rodada seguinte as respostas entram no banco. O recibo de cada arquivo e o de cada volta pela planilha ficam em
   `estado/duvidas_da_classificacao/recibos/`. O arquivo recusado fica sem recibo e a função termina com erro, que
   chega pelo e-mail dos alarmes.

### O e-mail das dúvidas não chegou

O endereço só recebe depois do clique no link do e-mail "AWS Notification - Subscription Confirmation", que a AWS manda
uma vez, quando o tópico é criado ou o endereço muda. Antes do clique a publicação dá certo e ninguém recebe. Para
conferir, liste as inscrições do tópico. A inscrição confirmada mostra o ARN inteiro, e a pendente mostra
`PendingConfirmation`.

```bash
aws sns list-topics --query "Topics[?contains(TopicArn, 'duvidas-da-classificacao')].TopicArn" --output text
aws sns list-subscriptions-by-topic --topic-arn <ARN do tópico> --query "Subscriptions[].SubscriptionArn"
```

Sem dúvida aberta não sai e-mail, e sem a planilha atualizada na rodada também não. Com dúvida aberta e erro no envio, a função da conferência de prorrogação termina
com erro e o alarme dela avisa.

### Trocar a pessoa que recebe as dúvidas

O endereço é um valor só, o segredo `EMAIL_DAS_DUVIDAS` do repositório. Sem o segredo, vale o endereço dos alarmes.

```bash
gh secret set EMAIL_DAS_DUVIDAS --repo ramonfilho/contato
```

O valor é digitado no Terminal e não aparece em arquivo nem em log. A publicação seguinte troca a inscrição do tópico,
e a pessoa nova recebe o e-mail de confirmação da AWS.

### A aba "Órgãos com potencial"

Desde 14/12/2026 a mesma planilha tem a aba "Órgãos com potencial", que a rotina das 08:45 reescreve inteira todo dia,
depois das dúvidas. Cada linha é um órgão que ainda não tem algum sistema nosso. As linhas vêm em quatro grupos: no topo
o órgão com algum sistema de contrato vencido, depois o que tem contrato que vence em até 120 dias, depois o que tem
dúvida, e por último o órgão sem contrato conhecido (o que só tem compra aberta fica neste último). Dentro de cada
grupo a ordem é alfabética, por estado, município e órgão:

| Coluna | O que traz |
|---|---|
| Órgão | A razão social do órgão no mapa. |
| Tipo | Prefeitura, Câmara ou Outro, com o tipo do mapa entre parênteses (serviço de água e esgoto, instituto de previdência, consórcio, associação de municípios). |
| Município e Estado | A cidade do órgão e a sigla do estado. |
| Sistemas que ainda não tem | Os produtos vendidos ao tipo do órgão que ele não tem, pelo nome do catálogo, separados por " \| ". O órgão sem contrato nenhum traz todos. |
| Contrato vencido | Entre os sistemas que faltam, os que o órgão já contratou e o contrato acabou. |
| Vence em até 120 dias | Entre os sistemas que faltam, os que têm contrato acabando em até 120 dias. |
| Em dúvida | Entre os sistemas que faltam, os que têm contrato ainda não lido ou lido com dúvida. |

A aba é só de leitura. O programa nunca lê o que está nela, então o que for digitado ali não chega ao banco e some na
rodada seguinte. Para anotar alguma coisa sobre um órgão, use outra aba ou outra planilha. O sistema com compra aberta
aparece só na coluna "Sistemas que ainda não tem".

Para reescrever a aba na hora, sem esperar as 08:45 e sem nenhum pedido ao Portal:

```bash
aws lambda invoke --function-name carga-mapa-conferencia-prorrogacao --cli-binary-format raw-in-base64-out \
  --payload '{"op": "orgaos"}' /dev/stdout
```

O resumo traz o campo `orgaos_com_potencial`, com `atualizada`, `linhas` (quantos órgãos a aba tem), `paginas` (quantos
pedidos a função fez ao banco) e `orgaos_do_mapa_lidos`.

**A aba não foi atualizada.** A falha da aba não para as dúvidas nem as conferências: a função roda tudo, o resumo diz o
motivo em `orgaos_com_potencial.erro` e a função termina com o erro `AbaDosOrgaosNaoEscrita`, que dispara o alarme
`carga-mapa-conferencia-prorrogacao-com-erro`. As causas:

1. "sem a planilha", "recebeu o código 403" ou "recebeu o código 404": são as três causas da seção "A planilha não foi
   atualizada", acima, com o mesmo conserto.
2. "a lista dos órgãos veio incompleta ou faltou tempo para gravar": a função não leu todas as páginas no tempo
   reservado (do segundo 120 ao 270), e a aba ficou como estava ontem. Chame a função com `{"op": "orgaos"}`, que
   começa a aba no segundo 0 e dá a ela 270 segundos em vez de 150.
3. "a lista dos órgãos não foi lida": a função do banco recusou ou não respondeu. O texto traz o motivo.
4. "a aba dos órgãos não foi reescrita inteira": o Google falhou no meio da gravação, e a aba pode ter linhas de hoje e de ontem
   misturadas. A rodada seguinte reescreve tudo.

**Desligar a aba, ou deixar só os órgãos com contrato ou compra.** As duas chaves ficam em
`carga_mapa/terraform/variables.tf` e valem na publicação seguinte. `orgaos_com_potencial_ligados = false` desliga a
aba, que fica como estava. `orgaos_so_com_contrato_ou_compra = true` tira da aba o órgão sem contrato vencido, sem
contrato que vence, sem compra aberta e sem dúvida, e a aba cai de milhares de linhas para centenas.

### Ensaiar a leitura pelo modelo e rodar a segunda leitura à mão

Os eventos são da função `carga-mapa-leitura-do-modelo`. O ensaio e o ensaio em lote não gravam nada na tabela da
classificação.

| O que faz | Evento |
|---|---|
| Relê até 100 pares que já têm resposta e compara com o banco | `{"op": "ensaio", "rota": "anthropic", "modo": "direto", "pares": 100}` |
| Relê dúvidas com o modelo forte, sem gravar, e conta quantas ele resolveria | `{"op": "ensaio", "leitura": "segunda", "pares": 70, "teto_desta_rodada_em_dolares": 5}` |
| Lê as dúvidas com o modelo forte e grava, com o teto do dia de US$ 2,00 | `{"op": "segunda_leitura"}` |
| A primeira passada no estoque das dúvidas, com o teto do dia aprovado de até US$ 45,00 | `{"op": "segunda_leitura", "teto_desta_rodada_em_dolares": 45}` |
| Manda ao lote da Anthropic até 100 dúvidas que o modelo forte já leu, para o Claude Opus 5.5 reler com o critério em cache, sem gravar no banco, com teto de US$ 1,50 por dia | `{"op": "ensaio_em_lote", "pedido": "enviar"}` |
| Pergunta pelo lote do ensaio e, quando ele acaba, grava o resultado em `modelo/entrada/leitura-diaria/ensaio_em_lote/` no bucket | `{"op": "ensaio_em_lote", "pedido": "colher"}` |
| Envia um lote de prova da segunda leitura em lote, com 5 dúvidas que o modelo forte já leu. A rodada seguinte do relógio colhe sem gravar no banco | `{"op": "prova_do_lote"}` |

A função tem 5 minutos por chamada, e a segunda leitura para sozinha quando o tempo acaba (`parou_no_tempo`). Repita
o mesmo evento até a resposta trazer `"leitura": "leu"` e `pares_que_ficaram_na_rodada` igual a 0. O gasto do dia é
somado no arquivo de estado dela, então a repetição continua de onde parou e nunca passa do teto do evento. Use
`--cli-read-timeout 330` na chamada, para a linha de comando não repetir o pedido sozinha.

Desde 14/12/2026 o relógio e a passada à mão com teto próprio têm cada um o seu gasto do dia, no mesmo arquivo de
estado (`segunda_leitura.json`): o relógio soma em `relogio_no_dia` e a passada com `teto_desta_rodada_em_dolares`
soma em `direto_no_dia`. A passada à mão não gasta os US$ 2,00 do relógio, e o gasto máximo de um dia é US$ 2,00 do
relógio mais o teto próprio da passada à mão (as passadas à mão do mesmo dia somam no mesmo gasto, então vale o maior
teto usado, até US$ 45,00). O evento `{"op": "segunda_leitura"}` sem teto próprio soma no gasto do relógio.

A segunda leitura do relógio vai pelo lote da Anthropic (`carga_mapa/segunda_em_lote.py`). O relógio de hora em hora
envia as dúvidas da fila num lote e colhe as respostas numa rodada seguinte, quando o lote acabou. O resumo da
rodada, no campo `segunda_leitura` do log da função, diz `lotes_enviados`, `lotes_colhidos`, `lotes_pendentes` e
`lotes_abandonados`, e a colheita traz `custo_medido_em_dolares`, `custo_medido_por_duvida_em_dolares` e
`pares_que_leram_do_cache`. O lote pendente fica em `modelo/entrada/leitura-diaria/segunda_leitura_em_lote.json` no
bucket, no campo `lote` (com o id `msgbatch_...`). O envio que ficou sem resposta fica no campo `enviando`, e a
rodada seguinte procura o lote dele na lista da Anthropic antes de enviar outro. O custo reservado de cada lote soma
em `relogio_no_dia`, e o que o lote custou de fato não devolve nada ao teto do dia. O erro do lote (envio recusado,
consulta que falha, lote deixado depois de 30 horas) sobe como erro da função e liga o alarme dela. A chamada à mão
`{"op": "segunda_leitura"}` continua direta, e ela não lê o par que está num lote pendente.

O lote mínimo. A rodada só envia o lote quando a fila tem pelo menos 5 dúvidas (`LOTE_MINIMO`, calculado no
`carga_mapa/segunda_em_lote.py`). Palavras do Ramon, 14/12/2026: "Eu precisaria que cada dúvida custasse no máximo 5
centavos." e "Cinco, pode segurar a dúvida para se juntar às outras." O critério é gravado no cache por um pedido do
lote e lido pelos outros, então a dúvida sozinha paga a gravação inteira: US$ 0,015582 (8,41 centavos). Com 4
dúvidas cada uma custa US$ 0,009460 (5,11 centavos) e com 5 custa US$ 0,009051 (4,89 centavos), abaixo do teto de
US$ 0,009259 (5 centavos a R$ 5,40 por dólar). Com menos de 5 dúvidas a rodada responde `"envio": "espera_juntar"`
dentro de `enviado`, e o resumo diz `duvidas_esperando_juntar` e `lote_minimo`. Não há prazo de espera nem erro: as
dúvidas ficam na fila até juntar 5, e a rotina das 08:45 manda para a planilha só o que o modelo forte já leu e
devolveu como dúvida. Quando o que sobra do teto do dia paga menos de 5 dúvidas, a rodada responde `parou_no_teto` e
o lote sai no dia seguinte. Para mudar o teto por dúvida ou o câmbio, troque `TETO_POR_DUVIDA_EM_CENTAVOS_DE_REAL`
ou `REAIS_POR_DOLAR` no módulo: o `LOTE_MINIMO` é recalculado na carga do módulo, e o teste
`tests/test_segunda_em_lote.py` fixa o valor de hoje.

Para enviar ou colher o lote sem esperar a virada da hora, chame a função com o evento do relógio, `{"op": "roda"}`.
A função não distingue essa chamada da do relógio: ela faz a leitura diária e depois o passo do lote, e soma o custo
reservado no mesmo `relogio_no_dia`. A primeira chamada envia o lote (com 5 dúvidas ou mais na fila e teto no dia), e
uma chamada depois que o lote acabou colhe. Use `--cli-read-timeout 330`, para a linha de comando não repetir o
pedido sozinha, e não chame nos minutos da rodada do relógio: duas rodadas ao mesmo tempo podem ler o estado sem
lote e enviar cada uma o seu.

O lote de prova. Com a fila vazia não há o que enviar, e o evento `{"op": "prova_do_lote"}` existe para conferir na
nuvem um envio e uma colheita de verdade. Ele pega 5 dúvidas que o modelo forte já leu (a operação
`classificacoes.lidas_pelo_modelo_forte` da função do banco, que só lê) e envia pelo envio de todo dia: o Fable 5.2,
o critério em cache e o custo máximo somado no `relogio_no_dia`, perto de US$ 0,19 reservados dos US$ 2,00 do dia. O
custo esperado é de US$ 0,045 (5 x US$ 0,009051), perto de 25 centavos de real. A resposta traz `"prova": true`,
`"envio": "enviado"` e o id do lote. A rodada seguinte do relógio (ou o evento `{"op": "roda"}` chamado à mão) colhe
o lote quando ele acabou. Na colheita do lote de prova a função do banco não é chamada: nenhuma resposta é gravada, a
classificação que vale não muda e nada novo vai para a planilha das 08:45 nem para o e-mail. O campo `colhido` do
resumo traz `"prova": true`, `"gravou_no_banco": false`, `respostas_lidas`, `pares_que_leram_do_cache`,
`custo_medido_por_duvida_em_dolares` e o caminho do arquivo com uma linha por par, em
`modelo/entrada/leitura-diaria/prova_do_lote/resultado_<id do lote>.json`. Com um lote pendente a prova responde
`"envio": "lote_pendente"` e não envia nada, e com o teto do dia gasto ela responde `parou_no_teto`. Enquanto o lote
de prova está pendente, as dúvidas de verdade esperam a rodada que o colhe. Não chame nos minutos da rodada do
relógio, pelo mesmo motivo do parágrafo acima.



## Levar os contratos de tribunal para a tabela comum e conferir

Desde 15/12/2026 o contrato lido do arquivo de um tribunal entra também na tabela `publicacao`, com a fonte na linha.
A carga nova já leva cada contrato que grava. Os que entraram antes (610.383 do Tribunal de Contas de Minas na carga de
12/12/2026) são levados por uma operação da função do banco, sem reler arquivo.

1. A migração 0023 entra antes do código novo, ou junto com ele, porque a gravação de contrato do código novo escreve
   na tabela `comparacao_do_contrato_com_outra_fonte`.
2. Levar, em fatias de 500, com uma chamada de cada vez (a trava de `contato/um_lote_por_vez.py`):

```bash
python -m contato.tce_mg levar --perfil agentes --limite 500 --pausa 2 --teto-da-fatia 8
```

   São 610.383 contratos em fatias de 500, 1.221 chamadas pela conta. Cada linha do registro sai com o dia e a hora, e
   a linha de cada fatia traz `proxima`, a posição em que a fatia seguinte começa. Desde 15/12/2026 a fatia lenta não
   encerra a carga:
   - A fatia que passa de `--teto-da-fatia` segundos já gravou. O comando espera e pede a seguinte.
   - A chamada que falha por tempo (o limite de 15 segundos da função, a leitura do `aws` ou um teto do banco) não
     conta como gravada. O comando espera e pede a mesma fatia, e levar de novo só troca as mesmas linhas.
   - A espera começa em `--espera` segundos (30), dobra a cada fatia lenta ou falha por tempo seguida e não passa de
     300. Uma fatia dentro do teto zera a conta. Com `--tentativas` seguidas (8, que somam 22 min e 30 s de espera),
     ou com um erro que não é de tempo, o comando para com código 1, diz o motivo em `parou_por` e imprime a posição
     e o comando inteiro de retomada (`retomar_com`), como este:

```bash
python -m contato.tce_mg levar --depois-de 2748951 --limite 500 --pausa 2 --teto-da-fatia 8 --tentativas 8 --espera 30 --perfil agentes
```

   Rodar sem `--depois-de` recomeça do início e só troca as linhas já levadas. Quando o processo é encerrado de fora,
   a posição é a `proxima` da última linha de fatia do registro.
   Nenhuma chamada ao modelo sai desta carga.
   Desde a entrega da conferência de vencimento com qualquer fonte (15/12/2026), cada contrato levado passa pela
   marca de produto na mesma transação, e a resposta traz `marcas` e `erro_marca`. O contrato marcado entra na fila
   da leitura pelo modelo (a seção "Marcar os contratos de uma fonte e acompanhar a fila do modelo", logo abaixo).
3. Conferir:

```bash
python -m contato.tce_mg contar --perfil agentes
```

   Desde 15/12/2026 a conta anda em fatias pela chave da tabela, porque a conta da `publicacao` inteira num pedido só
   foi cortada pelo banco aos 12 segundos depois da carga dos 610.383 contratos. O comando chama a função do banco uma
   vez por fatia, escreve o andamento na saída de erro (`fatia N ... proxima ...`) e imprime no fim uma resposta só,
   com as fatias somadas. Cada chamada para de abrir leitura aos 4 segundos, e cada leitura é cortada aos 5.
   `--fonte tce_mg` conta só as linhas de uma fonte, e `--lote` troca as linhas de cada leitura (5.000 quando não
   vem, até 50.000). Quando uma fatia volta com erro, a resposta traz `parou_por`, a `proxima` em que parou e a soma
   até ali, e o caminho é rodar de novo com `--lote` menor.

   A resposta traz `publicacoes_por_fonte`, e a linha `{"fonte": "tce_mg", "etapa": "contrato"}` tem de mostrar o
   total da tabela do arquivo. `comparacoes_entre_fontes` traz os resultados da comparação já feita.
4. A marca de produto vale para contrato de qualquer fonte, sem lista de fontes (`contato/marca.py`).

## O contrato repetido em duas fontes e a ordem de ligar a comparação

Desde 15/12/2026 o contrato repetido não vai ao modelo de novo. Palavras do Ramon, 15/12/2026: "mas no caso, só os
contratos que não são repetidos, né? Independente da fonte, se o contrato é repetido, não justifica re-classificar ele."

A fila (`classificacoes.sem_resposta`) aplica três regras ao contrato, e a primeira página diz em `fora_da_fila` quantos
pares cada uma segurou:

| Campo de `fora_da_fila` | O que ficou fora | Quando sai de lá |
|---|---|---|
| `repetidos` | o contrato ligado a uma cópia de outra fonte com a marca do mesmo produto | nunca vai ao modelo: usa a classificação da cópia na conferência de vencimento |
| `esperam_a_comparacao` | o contrato de fonte que se compara e que ainda não tem resultado | quando a comparação dele for gravada |
| `a_comparacao_nao_julga` | o contrato não achado que não tem data de assinatura (o de órgão sem CNPJ vai ao modelo desde 15/12/2026) | quando a constante `O_CONTRATO_SEM_DATA_DE_ASSINATURA_VAI_AO_MODELO` virar True (`contato/classificacao_do_contrato.py`) |

A ordem depois do deploy:

1. Marcar os contratos da fonte que já estavam na tabela (seção abaixo, `recalcular_marcas`). Essa passada não chama o
   modelo.
2. Comparar os suspeitos da fonte, à mão, pela peça única (`contato/comparacao_entre_fontes.py`). O contrato de
   fonte que está na lista `PARES` fica em `esperam_a_comparacao`, sem gastar leitura, até ter o resultado dele. O
   roteiro está na seção "Comparar os suspeitos de uma fonte com a outra fonte do par", logo abaixo. O relógio da
   comparação (`comparacao_tce_mg_ligada`, em `carga_mapa/terraform/variables.tf`) está ligado desde a entrega de
   15/12/2026, por ordem do Ramon ("ligar"), e compara sozinho o suspeito novo. O comando à mão serve para não esperar.
3. A leitura diária do modelo barato segue sozinha e lê só o contrato já comparado e que não é repetido.

A prova na nuvem: `classificacoes.sem_resposta` sem argumentos mostra `fora_da_fila.repetidos` maior que zero depois da
comparação, e a soma de `sem_resposta.pares` com os três campos dá o total de pares marcados sem resposta.

## Comparar os suspeitos de uma fonte com a outra fonte do par

Desde 15/12/2026 a comparação entre fontes é uma peça só (`contato/comparacao_entre_fontes.py`), e a fila dela traz
primeiro o contrato suspeito de produto nosso, que é o que a busca por palavras gravou em `contrato_potencial`. O
primeiro par é o arquivo do Tribunal de Contas de Minas (`tce_mg`) procurado no Portal (`pncp`).

Antes: o deploy desta entrega e da conferência de vencimento com qualquer fonte, e o passo 1 da seção acima, porque o
suspeito do tribunal só existe em `contrato_potencial` depois da passada da busca por palavras.

1. Rodar, com uma chamada de cada vez:

```bash
python -m contato.tce_mg comparar --perfil agentes --limite 200 --pausa 2 --teto-da-fatia 8
```

   Cada chamada compara até 200 suspeitos sem resultado. A conta para o primeiro tribunal: 3.171 suspeitos ÷ 200 por
   chamada = 15,9, que arredonda para 16 chamadas. Com 2 s de pausa e até 13 s por chamada, são até 4 minutos de
   relógio, mais os 3 minutos em que o comando espera cada rodada da coleta do Portal. O suspeito que já tem resultado
   não entra de novo, e com todos comparados a primeira chamada volta com zero. O comando para na fatia com erro, na
   fatia acima de 8 segundos ou na fatia que não comparou nenhum contrato, e diz o motivo em `parou_por`. Rodar de
   novo continua de onde parou, porque a fila é sempre "os suspeitos sem resultado".
2. A primeira prova é o resumo do próprio comando: `suspeitos_por_comparar` igual a 0 e `parou_por` nulo.
3. `python -m contato.tce_mg contar --perfil agentes` traz, em `comparacoes_entre_fontes`, o par `tce_mg` e `pncp` com
   os três resultados: `tem` (a cópia apontada), `nao_tem` (procurado e não achado) e `orgao_sem_cnpj` (sem CNPJ e sem
   os campos da outra busca, e por isso não procurado).
4. `classificacoes.sem_resposta` sem argumentos traz `fora_da_fila.esperam_a_comparacao` igual a 0. Antes da
   comparação esse campo tem o total dos pares de suspeito e produto do tribunal.
5. `situacao_do_orgao.contratos_por_fonte` mostra a linha da fonte `tce_mg` ao lado da do Portal.

### Refazer os contratos comparados antes das réguas de 15/12/2026

Desde 15/12/2026 o contrato de outro fornecedor não é mais ligado, e o contrato sem o CNPJ do órgão é procurado na
mesma cidade e no mesmo fornecedor. O que foi comparado antes só passa pelas réguas novas quando é refeito. Depois do
deploy com a migração 0026, e com a cópia principal no main novo (`git pull`), são dois comandos à mão, nesta ordem:

1. As ligações que existem. O comando passa só pelos contratos com resultado `tem` que são suspeitos ou têm a cópia
   suspeita. A ligação errada sai (o resultado vira `nao_tem`) ou é trocada pela cópia certa, na mesma linha:

```bash
python -m contato.tce_mg comparar --refazer-resultado tem --perfil agentes --limite 200 --pausa 2 --teto-da-fatia 8
```

   O resumo esperado, pela medição de 15/12/2026 feita só com leitura: 400 comparadas (319 suspeitos e 81 que só têm a
   cópia suspeita), 347 `tem` (332 `mesmo_valor` e 15 `mesmo_objeto`), 53 `nao_tem`, 3 chamadas e `parou_por` nulo.
   Nos 319 suspeitos, 286 continuam ligados e 33 perdem a ligação. O relógio pode ter ligado um contrato a mais antes
   do comando (o 2536524, que continua certo), e aí as duas primeiras contagens sobem em um.
2. Os contratos de órgão sem CNPJ, que ficaram como `orgao_sem_cnpj`, sem busca:

```bash
python -m contato.tce_mg comparar --refazer-resultado orgao_sem_cnpj --perfil agentes --limite 200 --pausa 2 --teto-da-fatia 8
```

   O resumo esperado: 294 comparadas, 37 `tem` (34 `mesmo_valor` e 3 `mesmo_objeto`), 254 `nao_tem` e 3
   `orgao_sem_cnpj`, que são os que também vieram sem o fornecedor.
3. A prova é repetir o primeiro comando. Ele passa pelos que continuam ligados, volta com `nao_tem` igual a 0 e não cria
   linha. O segundo, repetido, só passa pelos 3 que continuam sem os campos da busca.

O contrato que perde a ligação volta para a fila da leitura pelo modelo, porque deixa de ser repetido.

### Conferir que o relógio da comparação disparou sozinho

1. A regra é a `carga-mapa-comparacao-tce-mg`, no EventBridge Scheduler (grupo `default`), uma vez por noite, às 23:44
   na hora de Brasília, desde 23/12/2026. A cópia noturna do piloto roda às 23:50 e copia as ligações que ela gravou.
2. O log é o grupo `/aws/lambda/contato-venda-banco`. Cada chamada escreve uma linha que começa com
   `[contato-banco] contratos.comparar_entre_fontes: {"comparadas":`. Com erro, depois do nome da operação vem o texto do
   erro no lugar das contagens.
3. Os campos a olhar são `comparadas` e `suspeitos_por_comparar`. Com a fila em dia o segundo vem em 0, e quando ele não
   desce de uma noite para a outra a fila está parada. Carga grande de uma fonte pode passar dos 500 por noite, e a
   comparação à mão, na seção acima, esvazia a fila no mesmo dia. O `comparadas` conta também os suspeitos procurados de novo,
   que são os que saíram como `nao_tem` há mais de um dia (`DIAS_ATE_PROCURAR_DE_NOVO`, em
   `contato/comparacao_entre_fontes.py`), e por isso ele passa de 0 com a fila em dia.

### O resto do arquivo

O resto do arquivo (os contratos que não são suspeitos) só é comparado com `--com-o-resto`, e comparar ou não é
decisão do Ramon, ainda aberta. O relógio não passa por ele. O resultado `nao_tem` gravado em 12 e 13/12/2026 pode estar vencido, porque o Portal
recebeu contratos depois, e a operação aceita `refazer` verdadeiro, com o par e a posição, para comparar de novo. Para os
suspeitos isso não é preciso, porque o relógio procura de novo sozinho, uma vez por dia.

## Marcar os contratos de uma fonte e acompanhar a fila do modelo

Desde 15/12/2026 a marca de produto, a fila da leitura pelo modelo e a conferência de vencimento valem para contrato
de qualquer fonte da tabela `publicacao`. Palavras do Ramon, 12/12/2026: "Se é contrato, tem que ficar na mesma tabela
dos outros contratos, diferenciando por fonte."

1. O contrato que chega depois do deploy recebe a marca na mesma transação da gravação, sem passo à mão.
2. O contrato que já estava na `publicacao` antes do deploy fica sem marca até o recálculo passar por ele. A operação
   `recalcular_marcas` da função da migração (`contato/lambdas/migracao.py`) anda na ordem da fonte, e o `depois_de`
   com o nome da fonte e a chave vazia começa a rodada na primeira publicação dela:
   `{"op": "recalcular_marcas", "depois_de": ["<fonte>", ""]}`. Enquanto a resposta trouxer `fim` falso, a chamada
   seguinte leva o `proxima` da anterior em `depois_de`. Essa passada não chama o modelo.
3. A fila do modelo barato anda sozinha, pela rotina da leitura diária (`carga_mapa/leitura_do_modelo.py`), com o teto
   de US$ 2,00 por dia do código (`lote_modelo.TETO_EM_DOLARES`). No modo direto, o padrão do Terraform, a rodada de
   hora em hora lê um par por chamada até o gasto do dia chegar ao teto e continua no dia seguinte. No modo em lote,
   a fila maior que o teto é dividida: a rodada pede os pares do começo da fila que cabem no teto (`cabem_no_teto`) e
   o resto fica para o lote do dia seguinte. Nenhum dos dois modos pede teto próprio.
4. A conta para 3.731 pares, o tamanho da fila dos contratos do primeiro tribunal, com o objeto de 400 caracteres:
   em lote são 4 lotes (até 1.169 pares cada, a US$ 0,00171 por par, US$ 6,38 no total). No modo direto pela rota
   `amazon` cada par custa até US$ 0,00342, cabem 585 pares por dia, e a fila leva 7 dias e até US$ 12,76. Pela rota
   `anthropic` cada par custa até US$ 0,00085, cabem 2.362 por dia, e a fila leva 2 dias e até US$ 3,16.
5. A prova: a operação `situacao_do_orgao.contratos_por_fonte` da função do banco, sem campos, devolve uma linha por
   fonte com quantos contratos ela tem em `tem`, `vence` (acaba em até 120 dias) e `contrato_vencido`. A fonte do
   tribunal tem de aparecer ao lado da do Portal. O contrato marcado e ainda não lido pelo modelo já conta, como
   dúvida, e por isso a linha da fonte aparece logo depois do passo 2, antes de a fila do modelo acabar.

## Gravar os aditivos e as rescisões de tribunal e conferir a ligação

Desde 15/12/2026 o aditivo e a rescisão de contrato de qualquer fonte moram na tabela `termo_do_contrato`, e a ligação
(`contato/termo_do_contrato.py`) refaz na `publicacao` o fim pelos aditivos, a contagem de aditivos e a rescisão, com os
termos de todos os anos. A carga nova do leitor de tribunal já manda os termos de cada cidade antes dos contratos dela.
Para os contratos que já estão na base, a ordem é esta:

1. A migração 0024 entra antes do código novo, ou junto com ele, porque a gravação de contrato do código novo chama a
   ligação, que lê a tabela `termo_do_contrato` e escreve a coluna `rescindido_em` da `publicacao`.
2. Levar os contratos para a tabela comum (a seção acima), porque o termo só é ligado ao contrato que está na
   `publicacao`.
3. Gravar só os termos, relendo os pacotes do download, sem regravar contrato:

```bash
python -m contato.tce_mg carregar s3://<balde>/bruto/tce_mg/dt=<AAAA-MM-DD> --so-termos --perfil agentes
```

   Os pacotes de 2022 a 2026 trazem 535.984 aditivos e perto de 10.836 rescisões. Em lotes de 200 por cidade e ano são
   pelo menos 2.735 chamadas cheias à função do banco, mais uma chamada parcial por cidade e ano que tiver termo.
   Nenhuma chamada ao modelo sai desta carga.
4. Conferir:

```bash
python -m contato.tce_mg termos --perfil agentes --data-nova-depois-de 2036-12-31
```

   Esta conta também anda em fatias pela chave da tabela dos termos, com `--lote` e `parou_por` como no comando
   `contar` da seção acima, e imprime no fim a resposta somada.

   Na linha do tipo `aditivo` a resposta tem de dar 535.984 em `termos`, 389.793 em `com_contrato`, 146.191 em
   `sem_contrato` e 271.974 em `com_data`. Fora da lista, `aditivos_com_contrato_no_mesmo_ano` tem de dar 116.741 e
   `aditivos_com_contrato_em_outro_ano` 273.052 (os dois comparam o ano do arquivo do aditivo com o ano que a tabela do
   arquivo guarda para o contrato). `com_data_nova_depois_da_data_pedida` conta as datas digitadas erradas (39 depois
   de 31/12/2036), que ficam como vieram.
5. Trocar a regra da data que vale entre vários aditivos é trocar a constante `DATA_QUE_VALE_ENTRE_OS_ADITIVOS` e rodar
   o passo 3 de novo, que refaz a coluna de cada contrato.

## Gravar as apostilas do tribunal

Desde a migração 0033 (23/12/2026) a apostila é o terceiro tipo de termo da tabela `termo_do_contrato`. A carga de pasta
nova já a manda com os outros termos. As apostilas dos arquivos que já entraram vão por este comando, depois da publicação
e antes da carga das 21:00, com Contagem primeiro. O que ele não gravar, a primeira pasta nova grava:

```bash
~/.venvs/contato/bin/python -m contato.tce_mg apostilas ~/sistemas/venda/tce_mg/dt=<AAAA-MM-DD> --cidades 3118601 --perfil agentes
~/.venvs/contato/bin/python -m contato.tce_mg termos --perfil agentes
~/.venvs/contato/bin/python -m contato.tce_mg apostilas ~/sistemas/venda/tce_mg/dt=<AAAA-MM-DD> --perfil agentes
```

Com o arquivo de 17/12/2026, o primeiro comando envia e grava 1.367, e o segundo mostra 1.367 na linha do tipo `apostila`.
Rodar o primeiro de novo grava 0. O terceiro é o estado inteiro: 150.052 apostilas em 301 lotes de 500, com 2 s entre
eles. Ele para no lote que leva mais de 8 s ou que falha, e rodar de novo grava só o que falta. O comando não escreve em
contrato nenhum. A consulta da data do último reajuste está em `docs/banco_de_dados.md`, na tabela `termo_do_contrato`.

## O contrato que só veio em aditivo

Desde 16/12/2026 o contrato que a fonte só cita em aditivo conta como contrato ativo. Palavras do Ramon, 16/12/2026:
"Então precisa contar. Precisamos ter aditivos contando como contratos ativos." O leitor de tribunal acha esses
contratos nos pacotes de todos os anos, e a operação 48 da função do banco
(`termos_do_contrato.gravar_contratos_sem_o_original`) grava cada um como uma linha da `publicacao`, com
`aditivo sem o contrato original` na coluna `tipo`, quando a maior data nova de fim dos aditivos dele é de hoje em
diante e nenhuma rescisão o encerrou. O texto dos aditivos vai no objeto e passa pela mesma busca por palavras e pela
mesma fila do modelo barato de toda publicação.

A carga do tribunal faz esse passo no fim, e a carga das 21:00 da fonte fechada faz o passo sozinho na noite sem pasta
nova. Para rodar só ele, com a pasta que já entrou inteira, sem regravar contrato e sem fechar cidade no progresso:

```bash
~/.venvs/contato/bin/python -m contato.tce_mg aditivos-sem-contrato s3://carga-mapa-205138673153/bruto/tce_mg/dt=<AAAA-MM-DD> --perfil agentes
```

A operação 48 tem de estar na função do banco antes do comando, então ele roda depois da publicação. A saída termina
num JSON. `contratos_sem_o_original` diz quantos contratos ficaram contando, `contratos_com_outra_chave` quantos
contratos o aditivo citava por outra chave, e a linha `contratos que so vieram em aditivo` traz a resposta do banco:
`recebidos`, `gravados`, `sem_data_de_hoje_em_diante`, `encerrados_pela_rescisao`, `ja_tinham_o_original` e
`achados_da_busca`. Repetir o comando troca as mesmas linhas e não deixa nada em dobro. Com o arquivo de 11/12/2026,
num banco do Mac em 16/12/2026, foram 2.085 recebidos e 2.074 gravados, e o número cai a cada dia, porque o aditivo
que acaba antes de hoje deixa de contar.

Para conferir, sem ler a tabela inteira, as linhas de uma cidade, a consulta de leitura da seção "Fazer uma consulta
de leitura na base" serve, com o filtro da fonte, do tipo e da cidade:

```bash
aws lambda invoke --profile agentes --region us-east-1 --function-name contato-venda-banco \
  --cli-binary-format raw-in-base64-out \
  --payload '{"op": "consulta.ler", "sql": "SELECT chave_origem, orgao, vigencia_fim, cancelada FROM publicacao WHERE fonte = '\''tce_mg'\'' AND tipo = '\''aditivo sem o contrato original'\'' AND municipio = '\''<Cidade>'\'' LIMIT 20"}' \
  /tmp/consulta.json >/dev/null && cat /tmp/consulta.json
```

Quando o contrato original chega depois, com a mesma chave, a linha passa a ser a dele. Quando ele chega com outra chave,
os aditivos passam para ele e a linha do aditivo fica com `cancelada` = 1, sem ser apagada, e a situação do órgão deixa
essa linha fora da conta.

## A fonte fechada

O que é: a fonte fechada é a que só abre pelo navegador. Um programa no Mac entra no site todo dia e manda para a nuvem
o que mudou, e toda noite a nuvem carrega o que chegou. A primeira é o Tribunal de Contas de Minas (`tce_mg`), e a lista
das fontes é `FONTES`, em `contato/fonte_fechada.py`. O envio, o lugar no S3, a carga, o aviso e a prova são os mesmos
para qualquer uma. Desde 17/12/2026 a tarefa do Mac e o fluxo da nuvem estão ligados.

O caminho de um dia:

1. No Mac, o programa de download da fonte (`contato/jobs/tce_download.py`) entra no site uma vez e olha o pacote de
   cada ano, de 2022 ao corrente. A página do tribunal não mostra a data do pacote. Ela mostra a quantidade de arquivos
   e o tamanho, e o endereço do botão Baixar termina no número do pacote. Com os três iguais aos da última vez, nada é
   baixado e o dia fica como `sem_arquivo_novo`.
2. O ano que mudou é baixado (os contratos e a lista de órgãos dele) para a pasta `dt=<AAAA-MM-DD>`, em
   `~/sistemas/venda/tce_mg/`, com o `manifesto.json`. Ele lista cada arquivo com o tamanho e o hash, e diz em
   `completo` se o download terminou inteiro. O pacote gerado de novo com o mesmo conteúdo não vai para a nuvem.
3. Na mesma rodada, `contato/envio_de_fonte_fechada.py` manda a pasta para
   `s3://carga-mapa-205138673153/bruto/tce_mg/dt=<AAAA-MM-DD>/`, com o `manifesto.json` por último. Depois ele manda o
   `bruto/tce_mg/visita.json`, com a data da visita, e isso acontece também no dia sem arquivo novo.
4. Às 21:00 de Brasília, o fluxo `carga-mapa-fontes-fechadas` roda o job `contato/jobs/carga_fonte_fechada.py`. Ele
   carrega cada pasta completa que ainda não entrou, compara cada contrato com o que já está no banco e grava só o novo
   e o diferente. Na noite sem pasta nova ele roda só o passo do contrato que só veio em aditivo (a seção acima), com a
   pasta mais nova. No fim ele grava o resultado em `bruto/tce_mg/carga.json`.
5. Na primeira rodada do Mac depois disso, o aviso do arquivo novo lê o `carga.json` e troca para o resultado da pasta
   (a seção "O aviso do arquivo novo", abaixo).

A fonte tem duas datas, que são coisas diferentes. A última visita é o dia em que o Mac olhou o site inteiro, e a visita
atrasada é problema do Mac. A data do pacote é o dia em que o tribunal gerou o arquivo, e o pacote velho é o ritmo dele.
As duas estão no estado do Mac, em `ultima_visita` e em `gerado_no_tribunal_em` de cada pacote:

```bash
~/.venvs/contato/bin/python -m contato.jobs.tce_download --instancia venda --situacao
```

O que a comparação deixa passar:

- A mudança que só aparece na lista de órgãos de um ano espera a próxima mudança dos contratos daquele ano.
- O contrato que some do arquivo do tribunal continua no banco, porque nenhuma carga apaga linha.
- Se o tribunal gerasse um pacote novo com o mesmo número, a mesma quantidade e o mesmo tamanho na tela, a visita não
  veria a mudança. Para baixar tudo outra vez, apagar o campo `pacotes` de `~/sistemas/venda/tce_mg/estado.json`: a
  visita do dia seguinte baixa os cinco anos, e a nuvem continua gravando só o que é diferente.

### Enviar à mão

De dentro da cópia do repositório com a branch principal atualizada, com o perfil `agentes`:

```bash
~/.venvs/contato/bin/python -m contato.envio_de_fonte_fechada --fonte tce_mg --pasta ~/sistemas/venda/tce_mg/dt=<AAAA-MM-DD>
```

O código é 0 com a pasta inteira no S3 e 1 quando parou, com o motivo em `motivo`. Repetir o comando não deixa nada em
dobro: o arquivo que já está lá com o mesmo tamanho e o mesmo hash é pulado, e o envio interrompido continua do que
falta. Em 16/12/2026, às 11:29, a pasta de 11/12/2026 subiu por este comando (8 arquivos, 346 MB, agora com o hash
guardado), e o segundo envio não mandou nada.

### Carregar à mão

O perfil `agentes` não sobe contêiner, então o comando roda com o login de administrador. Ele sobe o contêiner das
fontes abertas com o job, do mesmo jeito que o fluxo das 21:00:

```bash
aws ecs run-task --profile ramon-admin --region us-east-1 --cluster carga-mapa --task-definition carga-mapa-fontes --launch-type FARGATE --network-configuration "awsvpcConfiguration={subnets=[$(aws ec2 describe-subnets --profile ramon-admin --region us-east-1 --filters Name=default-for-az,Values=true --query 'join(`,`, Subnets[].SubnetId)' --output text)],securityGroups=[$(aws ec2 describe-security-groups --profile ramon-admin --region us-east-1 --filters Name=group-name,Values=carga-mapa-fontes --query 'SecurityGroups[0].GroupId' --output text)],assignPublicIp=ENABLED}" --overrides '{"containerOverrides":[{"name":"fontes","command":["sh","-c","timeout -k 60 3h python -m contato.jobs.carga_fonte_fechada --instancia venda --fonte tce_mg"]}]}' --query 'tasks[0].taskArn' --output text
```

O que já entrou termina com `nada_novo`, sem gravar. Para gravar a pasta mais nova inteira outra vez, sem comparar, o
comando do job leva `--de-novo` depois de `--fonte tce_mg`. O contrato repetido atualiza a linha dele, e nenhuma linha
fica em dobro. Sem `--avisa-atraso`, a carga à mão não manda o e-mail da visita atrasada.

O resumo sai no log, com o perfil `agentes`:

```bash
aws logs tail /ecs/carga-mapa-fontes --profile agentes --region us-east-1 --since 4h --filter-pattern carga_fonte_fechada
```

A mesma rodada grava `bruto/tce_mg/carga.json`, que o aviso do arquivo novo do Mac lê. Para ler à mão, com o perfil
`agentes`:

```bash
aws s3 cp s3://carga-mapa-205138673153/bruto/tce_mg/carga.json - --profile agentes --region us-east-1
```

Ele traz `rodou_em`, o `carga` da noite e, em `pastas`, as últimas 30 pastas com `gravada` (e os contratos novos e
mudados) ou `falhou` (e o erro). `resultado_no_s3`, no resumo do log, diz se o arquivo subiu.

O campo `carga` diz o que aconteceu:

| `carga` | O que quer dizer |
|---|---|
| `gravada` | Havia pasta por carregar. `contratos` diz quantos eram novos ou diferentes, `contratos_iguais` quantos já estavam iguais no banco, e `origens` quais pastas foram lidas. |
| `nada_novo` | Toda pasta completa já tinha entrado. `aditivos_sem_contrato` traz o resultado do passo do contrato que só veio em aditivo, que roda nessa noite. |
| `sem_download` | O S3 não tem nenhuma pasta da fonte. |
| `manifesto_incompleto` | Há pasta, e nenhuma está inteira. |
| `outra_rodada` | Outra rodada da mesma fonte estava no meio, e esta saiu sem gravar, para nada entrar em dobro. |

A pasta incompleta que é mais nova do que todas as completas aparece em `recusados`, com o motivo.

### Provar a cadeia até a lista alvo

Depois do envio e da carga, com o perfil `agentes`, sem gravar nada em lugar nenhum:

```bash
~/.venvs/contato/bin/python -m contato.prova_de_fonte_fechada --fonte tce_mg --pasta ~/sistemas/venda/tce_mg/dt=<AAAA-MM-DD>
```

O programa confere cinco elos: o arquivo no S3 com o tamanho e o hash do Mac, a rodada da nuvem que terminou aquela data
no histórico de execução, um contrato do arquivo na tabela `publicacao`, o mesmo contrato explicando a situação do órgão
num produto do catálogo, e o órgão na lista alvo com esse produto. O código é 0 com a cadeia inteira, e a saída termina
num JSON com os fatos. O código 1 vem com a frase do elo que faltou.

Sem `--contrato <chave>` o programa escolhe o contrato: ele tenta até 40 dos que aquela rodada gravou, primeiro os que
entraram na base nela. O que não chega à lista sai em `tentados` com o motivo, e isso é normal, porque o contrato
repetido de outra fonte e o do órgão que já tem o produto ficam de fora dela. Quando a rodada gravou poucos contratos e
nenhum cita um produto do catálogo, `--contrato` segue um que já estava na base e veio igual no arquivo.

### Ligar

Depois da prova com um arquivo real, uma PR faz as duas mudanças:

1. Em `carga_mapa/terraform/variables.tf`, o padrão de `fluxo_fontes_fechadas_ligado` passa a `true`. A publicação cria
   o fluxo `carga-mapa-fontes-fechadas`, e a permissão para isso já está no papel dela.
2. O arquivo `com.bringdata.venda-tce-download.plist` sai de `launchd/desligados/` e vai para `launchd/`.

Os testes que conferem o estado desligado mudam na mesma PR (`tests/test_launchd.py` e
`tests/test_carga_fonte_fechada.py`). Depois do merge, com a cópia principal do Mac atualizada, a tarefa é instalada no
mesmo dia, antes das 19:00. Se nenhuma visita tiver chegado à nuvem, a primeira noite do fluxo manda o e-mail do atraso.

```bash
cp launchd/com.bringdata.venda-tce-download.plist ~/Library/LaunchAgents/ && launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.bringdata.venda-tce-download.plist && launchctl print gui/$(id -u)/com.bringdata.venda-tce-download | head -20
```

A primeira visita baixa os cinco anos, perto de 370 MB, porque o estado que está no Mac é o de 11/12/2026, de um formato
anterior. As visitas seguintes só baixam o que mudar.

Para desligar a tarefa do Mac: `launchctl bootout gui/$(id -u)/com.bringdata.venda-tce-download`.

Para desligar o fluxo da nuvem, voltar a variável para `false` não basta: o plano apagaria o fluxo, e a trava da
publicação recusa plano que apaga recurso. O administrador apaga o fluxo à mão, e logo depois entra a PR com a variável
em `false`. Uma publicação entre os dois passos criaria o fluxo de novo. Esse caminho nunca foi usado.

```bash
aws mwaa-serverless delete-workflow --profile ramon-admin --region us-east-1 --workflow-arn "$(aws mwaa-serverless list-workflows --profile ramon-admin --region us-east-1 --query "Workflows[?Name=='carga-mapa-fontes-fechadas'].WorkflowArn" --output text)"
```

### O que cada aviso quer dizer

Os dois prazos da visita atrasada foram decididos pelo Ramon em 17/12/2026 ("aviso: concordo com o prazo.", entrada
1056 do registro de decisões). Eles moram em `contato/fonte_fechada.py`, nas constantes `DIAS_SEM_VISITA_NO_CHAT` (2) e
`DIAS_SEM_VISITA_NO_EMAIL` (3).

| O que aconteceu | Por onde chega | O que fazer |
|---|---|---|
| A visita parou no teste de robô ou na recusa do site | Até 3 linhas no chat do Escritório, em toda resposta, até resolver | O que a própria linha diz. No teste de robô, uma pessoa resolve o quadro na aba parada, e a tarefa continua no dia seguinte. |
| A visita parou porque a caixa do teste abriu vazia (`caixa_do_teste_vazia`) | Duas linhas no chat do Escritório, até a visita voltar | Nada. A página do teste, que fica em outro servidor do Tribunal, não carregou. O Mac abre o portal de novo, uma vez, na primeira rodada do dia seguinte (Decisão 154, 23/12/2026). |
| O arquivo ou a data da visita não subiu para a nuvem | Duas linhas no chat do Escritório, com o motivo | Nada, se for rede: a rodada seguinte tenta de novo. Quando o motivo se repete, rodar o envio à mão e ler o erro. |
| A última visita completa ao site tem 2 dias ou mais | Linhas no chat do Escritório | Deixar o Mac ligado com o Safari aberto e conferir se a tarefa está carregada. |
| A última visita que chegou à nuvem tem 3 dias ou mais | Um e-mail por fonte e por atraso, pela regra `arquivo_atrasado` | O mesmo do item acima. O e-mail traz o motivo, quando o Mac conseguiu contar. |
| O tribunal não troca o arquivo há semanas, e a visita está em dia | Nenhum aviso | Nada. Quem decide quando o pacote muda é o tribunal. |
| A carga parou com erro ou passou de 3 horas | O e-mail do contêiner que parou com erro, pela regra `tarefa_parou_com_erro` | Ler o log com o comando acima. A rodada da noite seguinte continua das cidades que faltam, sem deixar nada em dobro, e a carga à mão faz o mesmo na hora. |
| O tribunal trocou o arquivo e o Mac baixou a pasta nova | Uma linha no chat do Escritório, em toda resposta, até alguém fechar | Esperar a carga das 21:00. A linha troca sozinha para o resultado na rodada seguinte do Mac. |
| A carga da pasta nova gravou | A mesma linha, com os contratos novos e mudados | Conferir a lista alvo e fechar o aviso (comando abaixo). |
| A carga da pasta nova falhou | A mesma linha, com o erro, e um e-mail por pasta pela regra `arquivo_atrasado`, além do e-mail do contêiner | Ler o log. A noite seguinte tenta de novo, e a carga à mão faz o mesmo na hora. |
| A pasta nova não entrou na carga da noite em que chegou | A linha com `carga_nao_rodou` no dia seguinte, e um e-mail pela regra `arquivo_atrasado` quando uma noite depois ela entra | Conferir se o fluxo existe (`fluxo_fontes_fechadas_ligado`) e o histórico do job. Com o fluxo desligado só a linha do chat avisa, porque o e-mail sai da própria carga. |

### A conferência da carga e o aviso de falha

Palavras do Ramon, 17/12/2026: "Que porra é essa de aviso? Falando toda hora que o Mac baixou e precisa de conferência?
A conferência tem que ser feita por uma própria LLM ou agente do sistema, porque humano não vai conferir isso aí todo dia
não. O aviso é só se falhar, não que precise de conferência."

Quando a visita baixa um pacote que mudou, nasce uma pendência em `~/.claude/avisos/conferencia_ativos.json`, que o
lembrete do chat não lê. Em cada rodada seguinte o Mac lê o `carga.json` com o perfil `agentes` e confere a pasta:

| Resultado da pasta | O que acontece |
|---|---|
| `carga_gravada` | A pendência sai. Silêncio, nenhuma linha no chat. |
| `carga_falhou` | Nasce a linha `tce_mg_arquivo_novo` em `ativos.json`, com o erro e o dia. |
| `carga_nao_rodou` (a noite do envio passou e a pasta não está no `carga.json`) | Nasce a mesma linha, dizendo que a carga não gravou e qual foi a última carga. |

Enquanto a pasta não sobe ou a noite do envio não passa, nada aparece. A linha de falha só sai com:

```bash
~/.venvs/contato/bin/python -m contato.aviso_do_arquivo_novo --fonte tce_mg          # mostra a conferência e o aviso abertos
~/.venvs/contato/bin/python -m contato.aviso_do_arquivo_novo --fonte tce_mg --fecha  # fecha a linha de falha
```

A pasta nova com a conferência ainda aberta toma o lugar dela e guarda, numa frase, o que ela dizia.

### Provar o aviso da visita atrasada

Com a tarefa do Mac fora do launchd, o comando atrasa a última visita completa em 3 dias no estado do Mac, grava o
aviso, confere pelo próprio lembrete do chat que a linha "há 3 dias" aparece e devolve os dois arquivos byte a byte:

```bash
~/.venvs/contato/bin/python -m contato.prova_do_aviso_de_atraso --instancia venda
```

Para ver a linha no chat de verdade, `--liga` deixa o atraso no lugar, e `--desliga` devolve tudo. Entre os dois, uma
mensagem no chat do Escritório mostra o aviso. A cópia dos arquivos fica em `~/sistemas/venda/tce_mg/prova_do_aviso/`, e
o comando recusa começar com uma prova já ligada ou com a tarefa do launchd carregada. O código é 0 quando passou, 1
quando a linha não apareceu e 2 quando recusou.

### Pôr outra fonte fechada

São quatro peças, e nenhuma muda o envio, a carga, o aviso ou a prova:

1. A linha da fonte em `FONTES`, em `contato/fonte_fechada.py`, com o nome, a descrição e o leitor.
2. O programa de download dela e a tarefa do launchd dele. O programa grava a pasta `dt=<AAAA-MM-DD>` só com o que
   mudou, com o `manifesto.json`, e o `visita.json` com a data da visita. No fim ele chama
   `envio_de_fonte_fechada.tenta` para a pasta e `tenta_visita` para a data.
3. O leitor dela, um módulo com `ja_carregado`, `carregar`, `DestinoBanco` e `contrato_no_arquivo`. O `carregar` grava o
   contrato na `publicacao` com o nome da fonte, e a data da pasta em `progresso_da_leitura_por_data_e_fonte`. Com
   `so_o_que_mudou`, ele grava só o registro novo ou diferente do que já está no banco.
4. O nome dela no padrão da variável `fontes_fechadas`, em `infra/github/agentes.tf`. O `tests/test_fonte_fechada.py`
   reprova quando essa lista e o registro não são iguais.
