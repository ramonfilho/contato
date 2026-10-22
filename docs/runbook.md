# Runbook

Uma entrada por sintoma, com o comando e o tempo que leva (engenharia, seção 3.13). As entradas
marcadas "a escrever" ganham o comando no dia em que o job correspondente existir. Tempo sem
fonte é [estimativa].

## Pausar uma instância

Ele quer parar o partido e deixar a venda rodando, ou vai viajar. Crie o arquivo `PAUSADO` na
pasta do banco da instância com o motivo dentro, e todo job confere esse arquivo antes do primeiro
passo (`Config.pausado`). Para a venda, o comando é
`echo "viagem ate 30/10" > ~/sistemas/venda/PAUSADO`. Para voltar, apague o arquivo com
`rm ~/sistemas/venda/PAUSADO`. Leva 10 segundos.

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
`contato/__init__.py` diz outra versão (`runs.versao` grava `v<__version__>`, e tem que ser a tag).
Depois faz fetch, checkout da tag, pip install, as migrações de cada instância e recarrega os plists
de `launchd/` da instância em `~/Library/LaunchAgents/` (bootout e bootstrap). Nenhuma rodada dispara
na hora, a não ser com `--kickstart`. Tempo medido às 16h43 de 22/10/2026, com as dependências já
instaladas: 3 segundos com o fetch do GitHub e 1 segundo com `--sem-fetch`. O critério de aceite da 1.7
é menos de 2 minutos, e uma tag com dependência nova soma o tempo do pip.
O launchd roda o código que estiver no clone, e o deploy deixa o clone na tag (HEAD solto): para voltar
a trabalhar, `git checkout main`, sabendo que a rodada das 06:50 seguinte roda o que o clone tiver
nessa hora.

## O banco disse database is locked

Dois processos tentaram escrever ao mesmo tempo e o segundo esperou mais de 30 segundos
(`busy_timeout`). Veja se há dois jobs da mesma instância rodando com `ps aux | grep contato`,
e espere o primeiro terminar. Se nenhum está rodando, a pasta de trava da rodada ficou para trás:
`~/sistemas/venda/logs/.rodada_<job>.lock`, que o `scripts/rodada.sh` limpa sozinho depois de 120
minutos, ou que você apaga com `rmdir`. Dois escritores juntos esperam a trava do SQLite em vez de
cair: `tests/test_migracoes.py` prova isso com processos de verdade.

## Conferir os segredos

Rode `python -m contato.segredos conferir venda`. A saída diz, para cada segredo do TOML, se o valor
viria do ambiente ou do Keychain, ou `AUSENTE` com o comando `security add-generic-password` para
gravar. Nunca imprime o valor. Sai 1 quando falta algum. Leva 2 segundos.

## O batimento não gravou

A tabela `heartbeat` não tem a linha de hoje para o job `vazio`. Confira o launchd com
`launchctl print gui/$(id -u)/com.bringdata.venda-batimento` (a linha `state =` e `last exit code`),
o log em `~/sistemas/venda/logs/rodada_vazio_<data>.log` e o `launchd_batimento.err.txt` da mesma
pasta. Para rodar agora, `launchctl kickstart gui/$(id -u)/com.bringdata.venda-batimento`, ou em
primeiro plano `bash scripts/rodada.sh vazio venda`. Se o plist não está carregado,
`scripts/deploy.sh <tag> venda` o recarrega. Leva 1 minuto.

Se o `launchd_batimento.err.txt` diz `/bin/bash: .../scripts/rodada.sh: Operation not permitted` e o
`last exit code` é 126, o programa do plist é o `/bin/bash`, e o macOS nega a Mesa (onde o clone mora)
ao bash chamado direto pelo launchd. O plist tem que chamar o lançador
`~/Library/Application Support/linkedin-diario/linkedin-diario`, com a permissão da Mesa que ele
aprovou em 23/09, e passar o job e a instância em `CONTATO_JOB` e `CONTATO_INSTANCIA`, porque o
lançador repassa só o caminho do script. Foi o que aconteceu às 16:27 de 22/10 na primeira carga.

## Rodar os testes

Com o venv ativo, `ruff check --select E9,F63,F7,F82 contato tests` e depois
`python -m pytest --cov=contato --cov-fail-under=60`. Os testes rodam sem rede e sem conta.
Leva uns 5 segundos [estimativa].

## Restaurar o backup

A escrever junto com o job de backup (engenharia 3.6). O comando de cópia será
`sqlite3 ~/sistemas/venda/venda.db ".backup ~/sistemas/backup/venda/<data>.db"`, e restaurar é
parar os jobs (PAUSADO), copiar o arquivo de volta e rodar `python -m contato.db versao venda`
para conferir.

## O WhatsApp Web perdeu o vínculo

A escrever junto com o remetente do WhatsApp. O sinal é o estado `falhou` com `classe_erro`
permanente em `fila_envio` e uma linha em `bloqueio`. O vínculo novo é peça dele (QR na tela).

## O Instagram pediu código

A escrever junto com o remetente do Instagram. O job pausa a conta em `conta_envio` por 48
horas e escreve a linha BLOQUEIO para a gestora. O código é peça dele.

## A fila travou

A escrever junto com o laço de tentativa. O sinal é `fila_envio` com `proxima_em` no passado e
`tentativas` abaixo de 3 sem mudar entre duas rodadas.

## Ler o log de uma rodada

A escrever junto com o log estruturado (engenharia 3.5). O caminho será
`logs/<instancia>/<job>/<aaaa-mm-dd>.jsonl`, uma linha JSON por evento, e a tabela `runs` tem o
resumo de cada rodada.

## Rodar uma rodada à mão

Em primeiro plano, com o venv ativo: `python -m contato.jobs.<nome> --instancia venda` (hoje só
`vazio`). Pelo mesmo caminho do launchd, com trava, limite de tempo e log:
`bash scripts/rodada.sh vazio venda`. Com o arquivo `PAUSADO` na pasta da instância, o job imprime o
motivo e sai com código 0 sem gravar nada. Código 3 é a guarda recusando a instância (o motivo sai em
stderr), e código 1 é o corpo do job falhando, com o traceback inteiro em `runs.erro`.

## Mudar o teto do dia

Edite `teto_dia_frios` em `instancias/venda.toml`, abra um pull request e instale a tag nova
com o `deploy.sh`. Nenhum número de teto muda sem ordem dele.
