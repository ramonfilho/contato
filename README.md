# contato

Núcleo dos dois sistemas de contato: a instância `venda` (a Bring Data contata prefeito,
secretário e órgão para vender o portfólio) e a instância `partido` (a DC-MG contata candidato e
liderança para fechar comissão municipal). Um pacote, dois bancos, nenhum dado em comum. A
separação é lei federal (Lei 9.504, art. 57-E, e Res. TSE 23.610, art. 31), e por isso o
`db.py` recusa abrir o banco de uma instância em nome da outra.

O desenho fica fora deste repositório. Os caminhos estão em `docs/arquitetura.md`.

O que o sistema já tem e o que ainda não tem está em `O_QUE_EXISTE.md`, na raiz, com o lugar de cada peça. Toda PR que
muda código atualiza esse arquivo, e o teste `tests/test_o_que_existe.py` reprova a que não atualiza (08/12/2026).

Estado em 11/11/2026 (ramo `modelo/gateway`): o batimento roda na nuvem. O agendamento `contato-venda-batimento` da AWS
(EventBridge Scheduler, us-east-1) chama a operação `batimento` da Lambda `contato-venda-banco` todo dia às 06:50 de
Brasília, desde 11/11/2026, e ela grava em `runs` a linha do job `vazio` que a visão `heartbeat` lê. O job do Mac
`com.bringdata.venda-batimento` foi desligado no mesmo dia, e o plist ficou em `launchd/desligados/` só como registro,
fora do `scripts/deploy.sh`.

Estado em 05/11/2026 (ramo `banco/postgres-fase1`): o banco é Postgres, pelo psycopg 3 (`contato/db.py`), com a URL
no segredo `banco_url` de cada instância, a trava consultiva por esquema em `db.escrever`, o id novo por `RETURNING id`,
a pausa em `meta` e um esquema por teste no Postgres local de `scripts/postgres_teste.sh`. Desde a fase 3 do porte o código
fala só Postgres (`%s`, `RETURNING id`, `rowcount`, a `Conexao` é a `psycopg.Connection`), sem camada de compatibilidade. O
SQLite ficou até a v0.2.1, como histórico (`docs/banco_de_dados.md`, seção 1). O banco da instância venda é o RDS
PostgreSQL 16.15 `contato-venda` em us-east-1 (Virgínia), criado em 05/11/2026 por `scripts/aws/criar_banco_rds.sh`, com a
0001 aplicada.

Estado em 23/10/2026 (v0.1.0 mais o branch `banco-revisao-2026-10-23`): o banco refeito, com 17 tabelas, 4 visões e 3 gatilhos, e `oportunidade` por órgão e produto. Configuração por instância, guarda de instância, banco em WAL com
migração numerada, chave de envio única, o molde de job com `runs` (o batimento é a visão `heartbeat`), a rodada vazia no
launchd (`com.bringdata.venda-batimento`, todo dia às 06:50, desligado em 11/11/2026), `rodada.sh`, `deploy.sh`, testes e CI.
Nenhum job envia nada nem chama modelo ainda. Toda chamada de modelo passa pela porta única `contato/modelo.py`, que
confere antes o portão `contato/limite.py` (`python3 ~/.claude/limite/limite.py status`). O juiz por IA
(`modelo.julgar`) mora no mesmo gateway: confere nome, cargo, número, data, órgão, tom e tamanho de uma mensagem
antes de ela sair, e ainda não está ligado a envio nenhum.

## Como rodar

    python3 -m venv ~/.venvs/contato
    source ~/.venvs/contato/bin/activate
    pip install -r requirements.txt
    pip install -e .
    ruff check --select E9,F63,F7,F82 contato tests
    python -m pytest --cov=contato --cov-fail-under=60
    python -m contato.db migrar venda
    python -m contato.jobs.vazio --instancia venda

O penúltimo comando aplica o esquema no Postgres da venda (a URL é o segredo `banco_url`: a variável
`CONTATO_VENDA_BANCO_URL` ou o item `venda.banco_url` do Keychain), e o último roda a rodada
vazia uma vez (uma linha em `runs`, que a visão `heartbeat` mostra como batimento). O Python é o 3.11.6 do pyenv do
Mac. As versões ficam fixadas em `requirements.txt` e só mudam por pull request.

## Estrutura

    contato/             o pacote
      config.py          lê instancias/<nome>.toml e o prefixo do launchd (a pausa mora em meta, pelo db.py)
      guarda.py          recusa o caminho, o ambiente e o banco da outra instância (seção 4 do desenho)
      segredos.py        o valor de cada segredo, do ambiente ou do Keychain, nunca do repositório
      db.py              Postgres pelo psycopg 3 (fase 1 do porte, 05/11/2026): trava consultiva por esquema no
                         db.escrever, migrações numeradas relidas sob a trava, URL no segredo banco_url
      envio.py           chave de envio única (sha256), o registro na fila e a conferência antes de enviar
      instagram.py       o registro do aquecimento do Instagram e os comentários a responder
      oportunidade.py    cria a oportunidade (órgão e produto) conferindo a instância e o catálogo
      heartbeat.py       lê a visão heartbeat (ultima_ok, ultima_falha, falhas_seguidas)
      limite.py          o portão do gestor de limite, antes de toda chamada de modelo (na Lambda, o interruptor
                         /contato/<instancia>/portao_modelo do Parameter Store: só `liberado` deixa passar)
      modelo.py          o gateway de modelo: a porta única até a Anthropic, com cache, lote, teto e custo em runs
      registro.py        o custo em runs: conexão direta no Mac e nos testes, ou a Lambda banco na nuvem
      nuvem.py           o pouco de AWS do pacote (Parameter Store e invocação de Lambda), com o boto3 importado na hora
      lambdas/           as duas Lambdas da tarefa 3: banco.py (lista fechada de operações, dentro da VPC, com o
                         batimento das 06:50 da nuvem) e porta.py (só a operação provar, fora da VPC). Nenhuma
                         operação aceita SQL que grave, e a consulta.ler aceita uma consulta de leitura escrita
                         na hora
      consulta_livre.py  as travas da consulta.ler: um comando só, SELECT ou WITH, transação só de leitura, 10
                         segundos, 500 linhas, e as tabelas pessoa e porta bloqueadas (docs/runbook.md)
      precos_modelo.json a tabela oficial de preços, com a data da conferência e a fonte
      precos/            o preço de disputa: planilha.py (a planilha de preço das Câmaras, o piso de R$ 2 mil de
                         lucro por mês e o valor por dispensa, em planilha_camara.json), praticados.py (o que as
                         Câmaras já pagaram, tirado do PNCP) e lance.py (o valor final mínimo do lance automático)
      jobs/base.py       o molde: guarda, pausa (meta), runs, corpo
      nao_contatar.py    as chaves de quem pediu para sair, conferidas antes de todo envio
      jobs/vazio.py      a rodada vazia do batimento
      jobs/carga_fontes.py  a carga das fontes públicas no banco (ibge, receita, tse, sapl), sem rede
      fontes/            um módulo por fonte pública da fase 0: baixar, ler e carregar (comum, ibge, receita, tse, sapl)
      conta/login.py     o login das contas do navegador (Instagram, WhatsApp) no perfil do Playwright da instância
      migrations/        0001_init.sql e as próximas, NNNN_nome.sql, sem salto na numeração
    instancias/          venda.toml e partido.toml, sem segredo
    launchd/             os plists versionados, um por rodada (com.bringdata.<instancia>-<nome>)
    tests/               pytest, roda sem rede e sem conta (os processos de verdade são locais), em cima do
                         Postgres de teste local (scripts/postgres_teste.sh iniciar, porta 5499, sem senha)
    scripts/rodada.sh    o que o launchd chama, pelo lançador do empregabilidade: trava por pasta, limite de
                         tempo, log na pasta da instância, job e instância em CONTATO_JOB e CONTATO_INSTANCIA
    scripts/postgres_teste.sh  sobe, para e mostra o Postgres 16 do Homebrew só para os testes (iniciar, parar, estado)
    scripts/deploy.sh    instala uma tag (e só uma tag, com o clone limpo), roda as migrações e recarrega os plists
    scripts/aws/         criar_banco_rds.sh, o roteiro que criou o banco do contato no RDS de us-east-1 em 05/11/2026,
                         gravou a URL no Keychain e roda de novo sem estragar nada, e montar_pacote_lambda.sh, que
                         monta o zip das duas Lambdas para Linux arm64 e python3.13 (requisitos_lambda.txt), sem AWS
    docs/                runbook.md, arquitetura.md, banco_de_dados.md (cada tabela e coluna) e revisao_banco/
    .github/workflows/   ci.yml (grep de segredo, lint, testes), que decide o merge, e revisao.yml (revisão da PR pelo
                         Claude, que só comenta e nunca segura o merge)

## Carga das fontes públicas (fase 0)

Os módulos de `contato/fontes/` baixam e leem o IBGE, o Siconfi, o cadastro de CNPJ da Receita, os candidatos do
TSE 2024 e os vereadores dos SAPL das câmaras. O job `contato/jobs/carga_fontes.py` grava tudo no banco da
instância, sem rede, e rodar de novo atualiza as linhas sem duplicar. Os arquivos baixados ficam fora do
repositório, em `~/sistemas/dados_fontes` (ou na pasta de `CONTATO_DADOS`).

    python -m contato.fontes.ibge baixar --uf MG
    python -m contato.fontes.tse baixar
    CONTATO_RECEITA_COMPARTILHAMENTO=<identificador do link público> python -m contato.fontes.receita baixar
    python -m contato.fontes.receita filtrar --uf MG
    python -m contato.fontes.sapl coletar --uf MG
    python -m contato.jobs.carga_fontes --instancia venda --fonte todas --uf MG

O TSE entra com duas eleições, a municipal de 2024 e a geral de 2022. A venda carrega os órgãos e só os eleitos que
ocupam o cargo: prefeito, vice e vereador de 2024, e governador, vice-governador, senador e deputado de 2022, ligados ao
estado. O partido carrega todo candidato das duas eleições, eleito ou não (prefeito, vice, suplente e não eleito
incluídos), e nenhum órgão. O presidente e o vice-presidente eleitos em 2022 vêm, nas duas instâncias, com
`--fonte tse --uf BR`. O envio continua igual: o
partido recusa a mensagem para prefeito, vice e os agentes públicos dos órgãos
(`envio.PAPEIS_NUNCA_NO_PARTIDO`), e a venda para suplente, não eleito e liderança.
Os passos e as contagens esperadas estão em `docs/runbook.md`.

## Segredos

Nenhum segredo entra no repositório, e a CI falha quando acha um. O TOML de cada instância
guarda só o nome da variável. No Mac o valor fica no Keychain, gravado uma vez com
`security add-generic-password -s contato -a venda.anthropic -w`. No servidor fica em
`/etc/contato/venda.env` com `chmod 600`, carregado pelo `EnvironmentFile=` do systemd. O pacote
lê primeiro a variável de ambiente e depois o Keychain, e o valor nunca aparece em log nem em
mensagem de erro.

## Login das contas do navegador

As contas que rodam no navegador (Instagram e WhatsApp Web) ficam logadas no perfil persistente do
Playwright de cada instância, que é o `perfil_navegador` do TOML: `~/.config/venda/playwright` na
venda e `~/.config/dcmg/playwright` no partido. O comando

    python -m contato.conta.login --instancia venda --canal instagram --com-tela

abre o Chromium do Playwright com tela nesse perfil, na página de login do canal (`--conta` é o
mesmo que `--canal`). Quem roda o `--com-tela` é o Ramon, no Terminal dele, porque a janela vem para
a frente da tela e o comando fica parado até ela fechar. Ele digita a senha e o código na página e
fecha a janela, e o comando confere a sessão sem tela. A senha e o código nunca passam pelo programa,
que só abre a página, e antes de abrir o perfil o comando desliga o gerenciador de senhas do Chromium
no `Default/Preferences`, para o navegador não oferecer guardar a senha. Para conferir depois, sem
tela, troque `--com-tela` por `--confere`. Os dois modos saem 0 com a sessão logada, 1 deslogada, sem
perfil ou interrompida por Ctrl+C, 3 quando a guarda recusa a instância, o perfil ou a pasta do log, e
4 quando o Playwright falha (Chromium não instalado, site fora do ar). A linha do log fica em `~/sistemas/<instancia>/logs/login_<data>.log` e diz
só a hora, a instância, a conta e o resultado. O Playwright está fixado no `requirements.txt`, e o
Chromium dele se instala uma vez com `python -m playwright install chromium`.

## Runbook resumido

Para pausar uma instância, `python -m contato.db pausar venda "viagem ate 30/10"` grava o motivo em
`meta`, e `python -m contato.db retomar venda` tira a pausa. Para rodar as migrações à mão, `python -m contato.db migrar venda`.
Para trocar de versão, ou voltar para a anterior, `scripts/deploy.sh <tag> venda`. A `v0.0.1` não
serve de volta, porque não tem o plist nem o `scripts/rodada.sh`. O batimento roda no agendamento
`contato-venda-batimento` da AWS às 06:50 de Brasília desde 11/11/2026, e o job do Mac `com.bringdata.venda-batimento`
foi desligado no mesmo dia. Para rodar a rodada vazia agora, no Mac e em primeiro plano, `bash scripts/rodada.sh vazio venda`,
e o log fica em `~/sistemas/venda/logs/rodada_vazio_<data>.log`. Quando o banco disser `canceling statement due to lock timeout`, outro
job da mesma instância está escrevendo: espere ele terminar. O runbook inteiro, por sintoma, está em
`docs/runbook.md`.
