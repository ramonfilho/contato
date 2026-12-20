# Como se desenvolve no contato

Este arquivo vale para toda sessão e todo agente que muda código, teste, script ou doc neste repositório. O padrão
veio da Bring Data (a seção "Worktree por frente" de `/Users/ramonmoreira/Desktop/bring_data/V2/CLAUDE.md` e os
scripts de `bring_data/scripts/`) e entrou aqui em 13/11/2026. Onde o contato fazia diferente, ficou o da Bring
Data, e a seção 5 diz o que mudou.

## 1. O fluxo, do começo ao fim

1- **Abrir a sala.** `bash scripts/feature-start.sh <ramo>` busca o `origin/main` e cria uma sala (worktree, uma
   pasta própria com o ramo da frente) em `~/contato.worktrees/<ramo>`, sempre a partir do `origin/main` atual. A
   base nunca é a main local, que fica velha quando outra sessão avança a main.
2- **Trabalhar na sala.** Código, teste e doc da frente só mudam dentro dela. A pasta principal
   (`/Users/ramonmoreira/Desktop/bring_data/contato`) fica na main e não recebe edição de código. A seção da frente no
   histórico vai num arquivo próprio, `docs/mudancas/<ramo>.md`, que começa pela linha
   `## Sem tag, <data> (branch <ramo>)`. Desde 15/12/2026 nenhuma PR escreve no topo do `CHANGELOG.md`, porque duas PRs
   abertas escreviam no mesmo ponto e a segunda conflitava sempre. O teste `tests/test_mudancas.py` reprova a que
   escreve, e `python scripts/junta_mudancas.py mover` leva para o arquivo do ramo a seção de uma PR aberta antes.
3- **Commitar no fim de cada passo.** A mensagem diz o que mudou no sistema e por quê. Ela nunca cita pessoa nem
   "pedido de alguém", porque quem lê o log é engenheiro. Quando quem escreve é uma sessão, a mensagem termina com a
   linha `Co-Authored-By` do modelo.
4- **Fechar num comando.** `bash scripts/feature-finish.sh "mensagem"`, de dentro da sala, faz o commit automático do
   que estiver pendente, roda o lint da CI e a suíte inteira com o Postgres de teste, dá push do ramo, abre a PR (ou
   usa a que já está aberta), espera a CI (só o workflow CI, pelo `scripts/espera_ci.py`, e a revisão automática
   que falha vira aviso com o link do log) e faz o squash merge na main. Com a CI vermelha o script para antes do
   merge, e a sala continua aberta para o conserto. A frente só conta como fechada com a PR fundida.
5- **Merge sem pedir.** Abriu PR, funde na sequência (Bring Data, 16/08/2026: "Não existe 'meu merge'. Fez PR, faz o
   merge."). A exceção única é a mudança que o Ramon marcou como decisão aberta dele, e aí o fechamento é
   `bash scripts/feature-finish.sh --sem-merge "mensagem"`.
6- **Etiqueta.** Quando a versão sobe (`contato/__init__.py` e o `python scripts/junta_mudancas.py`, que põe no
   `CHANGELOG.md` as seções de `docs/mudancas/` e apaga os arquivos), a sessão cria a
   etiqueta no commit da main com a CI verde e dá push dela, sem pedir (regra do escritório de 05/11/2026). O
   `scripts/deploy.sh` só instala etiqueta.
7- **Limpar.** `bash scripts/worktree-janitor.sh` mostra as salas e os ramos cujo trabalho já está na main, e
   `--apply` remove. Sala com mudança sem commit nunca é removida.

## 2. O que nunca entra no repositório

1- Dado, por formato e não por conteúdo: `*.csv`, `*.parquet`, `*.xlsx`, banco (`*.db`, `*.sqlite`) e `.env`. O dado
   vive em `~/sistemas/<instancia>/` e no RDS. A regra veio da Bring Data, que achou em 14/08/2026 um parquet com
   202.219 e-mails reais versionado havia cinco meses.
2- Segredo e dado pessoal (chave, senha, URL com senha, CPF). O job `segredos` da CI barra pelo grep.
3- Push direto na main e push forçado. O `.githooks/pre-push` recusa os dois.

## 3. As travas e onde elas moram

1- **A trava do push** fica em `.githooks/pre-push` e vale para o clone inteiro, salas incluídas, depois de
   `git config core.hooksPath .githooks` (o `feature-start.sh` faz). Ela substitui a proteção da main que a Bring
   Data tem no GitHub. Nasceu quando o contato era privado, e proteção de ramo em repositório privado exige plano pago.
   Desde 13/12/2026 o repositório é público, por decisão do Ramon, e fica assim até os primeiros clientes (19/12/2026
   às 16:57:13: "Deixei público pra não ter que pagar upgrade. Ninguém vai olhar esse repositório hoje. Quando
   tivermos os primeiros clientes, aí sim."). Tudo o que entra no repositório, inclusive o log da CI, é público.
2- **A CI** (`.github/workflows/ci.yml`) roda em toda PR, em todo push na main e em toda etiqueta: grep de segredo,
   ruff com as regras que quebram em execução, e pytest em Python 3.11 com Postgres 16 e piso de cobertura de 60%.
3- **A revisão automática** (`.github/workflows/revisao.yml`) comenta a PR como um segundo desenvolvedor. Ela só roda
   com o segredo `CLAUDE_CODE_OAUTH_TOKEN` no repositório (seção 4) e nunca segura o merge: o `feature-finish.sh`
   espera só os checks do workflow CI. Quando ela falha, o passo "motivo da falha da revisão" mostra no log e no
   resumo da execução a mensagem final do Claude (o texto do erro), sem a conversa e sem o segredo.
4- **O Dependabot** (`.github/dependabot.yml`) abre, toda segunda, PRs agrupadas de versão menor e de correção, e
   `.github/workflows/dependabot-merge.yml` funde sozinho, por squash, a PR do Dependabot quando o workflow CI termina
   verde nela (26/11/2026). PR vermelha fica aberta até alguém consertar numa sala, e PR de outro autor não é tocada.
4.1- **A trava do commit** fica em `.githooks/pre-commit` (26/11/2026) e recusa commit na main e commit na pasta
   principal em qualquer ramo, com a mensagem apontando o `feature-start.sh`, porque em 16/11/2026 um agente do
   escritorio criou um ramo na pasta principal, commitou ali e pulou o `feature-finish.sh`. Na sala o commit passa.
5- **Dois hooks do Claude Code** moram em `.claude/hooks/`, com teste em `tests/test_padrao_desenvolvimento.py`:
   5.1- `codigo_na_principal.py` (antes de editar) recusa editar código na pasta principal e manda abrir uma sala.
   5.2- `commit_pendente.py` (no fim do turno) devolve o turno à sessão, uma vez, quando ela editou arquivo de um
        clone do contato e deixou sem commit. Ele olha só os arquivos que aquela sessão editou.

## 4. O que depende do Ramon

1- **Registrar os dois hooks, num comando só.** As sessões do Escritório abrem na pasta `empregabilidade`, então o
   registro vai na configuração de projeto dela. No Terminal:

   ```
   python3 /Users/ramonmoreira/Desktop/bring_data/contato/scripts/registrar_hooks.py /Users/ramonmoreira/Desktop/empregabilidade/.claude/settings.json
   ```

   O programa (`scripts/registrar_hooks.py`, com teste em `tests/test_registrar_hooks.py`) guarda uma cópia do arquivo
   ao lado dele, com o sufixo `.bak_2026-11-13`, e acrescenta só as duas regras: a trava de código na pasta principal
   (evento PreToolUse, matcher `Edit|Write|MultiEdit|NotebookEdit`) e a trava de commit (evento Stop). O resto do
   arquivo, como os dois hooks da voz, fica como está. Regra que já existe não entra de novo, e rodar duas vezes não
   muda nada. No fim ele relê o arquivo, confere que o JSON é válido e tem as duas regras, e imprime o que acrescentou.
   Arquivo que não existe ou não é JSON válido fica intocado, e o programa sai com erro.

   O `/hooks` da versão instalada (2.1.317) só mostra os hooks, então ele serve para conferir: numa sessão nova aberta
   em `/Users/ramonmoreira/Desktop/empregabilidade`, o PreToolUse mostra o `codigo_na_principal.py` e o Stop mostra o
   `voz.py` e o `commit_pendente.py`. Os dois hooks bloqueiam saindo com o código 2, que é também o código do `python3`
   quando o arquivo não existe. Por isso o programa recusa registrar hook que não está no disco, e se a pasta do
   contato mudar de lugar, os dois blocos novos saem da configuração.
2- **Ligar a revisão automática.** No Terminal, `claude setup-token` mostra um token do plano. Depois de copiar
   o token inteiro, o comando abaixo grava o segredo sem quebra de linha nem espaço e roda de novo a revisão da PR #12,
   que serve de prova:

   ```
   pbpaste | tr -d '[:space:]' | gh secret set CLAUDE_CODE_OAUTH_TOKEN --repo ramonfilho/contato
   gh run rerun 43507738619 --repo ramonfilho/contato
   ```

   Colar o token no pedido do `gh secret set` falhou em 13/11/2026: a revisão das PRs 7 a 12 terminou em 2 segundos
   com "Failed to authenticate. API Error: 401 Invalid bearer token" (lido pelo passo "motivo da falha da revisão"
   do `revisao.yml`). A causa provável é o token quebrado em duas linhas na tela do terminal, porque o pedido do gh
   guarda só a primeira linha colada. A revisão passa a consumir a cota do plano, sem fatura extra.

## 5. O que mudou em 13/11/2026 (contato antes, Bring Data depois)

| Assunto | Antes, no contato | Agora, pelo padrão da Bring Data |
|---|---|---|
| Fechar a frente | A sessão fundia o ramo na main na própria máquina, com commit de merge ("Merge do ramo X na main"), e dava push da main. Só 3 frentes passaram por PR | Toda frente fecha por PR e squash merge no GitHub, logo depois da CI verde, pelo `feature-finish.sh` |
| Commit | Regra escrita no escritório (02/11/2026), cumprida de memória | `feature-finish.sh` commita o pendente, e o hook `commit_pendente.py` segura o fim do turno com arquivo sem commit |
| Salas | `contato-ramos/` dentro de `Desktop/bring_data`, criadas à mão | `~/contato.worktrees/`, fora do Desktop, sempre do `origin/main`, pelo `feature-start.sh` |
| Pasta principal | Ficava no ramo da última frente (`modelo/gateway` em 13/11) e recebia código | Fica na main, e o hook `codigo_na_principal.py` recusa código nela |
| Proteção da main | Nenhuma | `.githooks/pre-push` recusa push na main e push forçado |
| Suíte antes da PR | Costume | Passo obrigatório do `feature-finish.sh` |
| Dado no repositório | Banco e `.env` ignorados | Também `*.csv`, `*.parquet` e `*.xlsx` |
| Dependências | Sem varredura | Dependabot semanal |
| Limpeza | Salas antigas acumuladas | `worktree-janitor.sh` |

Ficou como era, porque o contato já tinha e a Bring Data não contradiz: a etiqueta com o `CHANGELOG.md` e o deploy por
etiqueta, o grep de segredo na CI, o piso de cobertura de 60% (a Bring Data mede 14% e só sobe o piso quando a medida
sobe) e o Postgres de teste na CI. Não veio porque não se aplica: o canário do Cloud Run e o portão do modelo da Bring
Data (o contato não tem serviço no Cloud Run nem modelo treinado), e a regra de não pôr fixture em `tests/fixtures/`
(lá a pasta é ignorada pelo `.gitignore`, aqui ela é versionada).
