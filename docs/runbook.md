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

Rode `scripts/deploy.sh v0.1.0 venda` para instalar uma versão, e `scripts/deploy.sh v0.0.1 venda` para
voltar (sem o nome da instância, o script migra as duas). O script recusa três coisas antes de mexer
em qualquer arquivo: clone com mudança não commitada, nome que não é tag, e tag cujo
`contato/__init__.py` diz outra versão (`runs.versao` grava `v<__version__>`, e tem que ser a tag).
Depois faz fetch, checkout da tag, pip install, as migrações de cada instância e recarrega os plists
de `launchd/` da instância em `~/Library/LaunchAgents/` (bootout e bootstrap). Nenhuma rodada dispara
na hora, a não ser com `--kickstart`. Leva menos de 2 minutos (o critério de aceite da 1.7).
O launchd roda o código que estiver no clone, e o deploy deixa o clone na tag (HEAD solto): para voltar
a trabalhar, `git checkout main`, sabendo que a rodada das 06:50 seguinte roda o que o clone tiver
nessa hora.

## O banco disse database is locked

Dois processos tentaram escrever ao mesmo tempo e o segundo esperou mais de 30 segundos
(`busy_timeout`). Veja se há dois jobs da mesma instância rodando com `ps aux | grep contato`,
e espere o primeiro terminar. Se nenhum está rodando, o arquivo de trava da rodada ficou para
trás: a rodada (a escrever) usa a trava por pasta do `rodada.sh` do empregabilidade, que se limpa
sozinha depois de 120 minutos.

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

A escrever junto com o primeiro job. O comando será
`python -m contato.jobs.<nome> --instancia venda`.

## Mudar o teto do dia

Edite `teto_dia_frios` em `instancias/venda.toml`, abra um pull request e instale a tag nova
com o `deploy.sh`. Nenhum número de teto muda sem ordem dele.
