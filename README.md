# contato

Núcleo dos dois sistemas de contato: a instância `venda` (a Bring Data contata prefeito,
secretário e órgão para vender o portfólio) e a instância `partido` (a DC-MG contata candidato e
liderança para fechar comissão municipal). Um pacote, dois bancos, nenhum dado em comum. A
separação é lei federal (Lei 9.504, art. 57-E, e Res. TSE 23.610, art. 31), e por isso o
`db.py` recusa abrir o banco de uma instância em nome da outra.

O desenho fica fora deste repositório. Os caminhos estão em `docs/arquitetura.md`.

Estado em 22/10/2026: esqueleto de engenharia (configuração por instância, banco em WAL com
migração numerada, chave de envio única, testes, CI). Nenhum job envia nada ainda.

## Como rodar

    python3 -m venv ~/.venvs/contato
    source ~/.venvs/contato/bin/activate
    pip install -r requirements.txt
    pip install -e .
    ruff check --select E9,F63,F7,F82 contato tests
    python -m pytest --cov=contato --cov-fail-under=60
    python -m contato.db migrar venda

O último comando cria `~/sistemas/venda/venda.db` e aplica o esquema. O Python é o 3.11.6 do
pyenv do Mac. As versões ficam fixadas em `requirements.txt` e só mudam por pull request.

## Estrutura

    contato/             o pacote
      config.py          lê instancias/<nome>.toml e entrega cada segredo pelo nome da variável
      db.py              SQLite em WAL, BEGIN IMMEDIATE, migrações numeradas, guarda de instância
      envio.py           chave de envio única (sha256) e o registro da mensagem na fila
      migrations/        0001_init.sql e as próximas, NNNN_nome.sql, sem salto na numeração
    instancias/          venda.toml e partido.toml, sem segredo
    tests/               pytest, roda sem rede e sem conta
    scripts/deploy.sh    instala uma tag e reinicia os timers (esqueleto)
    docs/                runbook.md e arquitetura.md
    .github/workflows/   ci.yml (grep de segredo, lint, testes) e revisao.yml

## Segredos

Nenhum segredo entra no repositório, e a CI falha quando acha um. O TOML de cada instância
guarda só o nome da variável. No Mac o valor fica no Keychain, gravado uma vez com
`security add-generic-password -s contato -a venda.anthropic -w`. No servidor fica em
`/etc/contato/venda.env` com `chmod 600`, carregado pelo `EnvironmentFile=` do systemd. O pacote
lê primeiro a variável de ambiente e depois o Keychain, e o valor nunca aparece em log nem em
mensagem de erro.

## Runbook resumido

Para pausar uma instância, crie o arquivo `PAUSADO` na pasta do banco com o motivo dentro, e
apague o arquivo para voltar. Para rodar as migrações à mão, `python -m contato.db migrar venda`.
Para trocar de versão, ou voltar, `scripts/deploy.sh v0.0.1`. Quando o banco disser
`database is locked`, outro job da mesma instância está escrevendo: espere ele terminar. O
runbook inteiro, por sintoma, está em `docs/runbook.md`.
