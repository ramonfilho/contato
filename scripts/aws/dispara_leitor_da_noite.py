#!/usr/bin/env python3
"""Disparo à mão do leitor da noite (python -m contato.leitor_da_noite), uma vez, sem o login de administrador.

O workflow .github/workflows/leitor-da-noite-manual.yml chama este programa com o papel da publicação (OIDC, só na main).
Entrada: o nome do disparo e, opcional, --decretos (o campo "decretos" do workflow, que é o botão do item 0.1.7: a atualização das
fontes varre os decretos de Contagem nesta rodada, sem esperar os 30 dias). O programa lê o agendamento das 00:30
(carga-mapa-compras-leitura-imagem).
O que acontece, nesta ordem:
1- Recusa nas 2 horas antes de cada início agendado e na 1 hora depois dele (hoje o único é o das 00:30 de Brasília, então de 22:30 a
   01:30). As 2 horas antes existem porque um disparo à mão feito depois das 22:30 pode ainda estar rodando às 00:30, e o leitor não
   tem trava de execução única. A lista dos inícios foi levantada em 21/12/2026 no EventBridge Scheduler (só o agendamento
   carga-mapa-compras-leitura-imagem usa essa definição de tarefa, e nenhuma regra de evento a usa). Se o agendamento mudar de
   horário, o programa recusa até esta lista ser atualizada.
2- Lê do agendamento a definição de tarefa, o tipo de lançamento e a rede. As variáveis de ambiente do leitor moram na
   definição de tarefa, então a rodada à mão sobe com as mesmas que a das 00:30 sobe, sem copiar valor nenhum.
3- Recusa se já há tarefa dessa definição rodando (a rodada agendada, ou uma à mão que escapou da trava do workflow).
4- Sobe UMA tarefa (ecs run-task) e acompanha até ela parar. Com --decretos, a tarefa sobe com a variável
   LEITOR_DA_NOITE_DECRETOS_AGORA=1 (containerOverrides, só essa variável: o resto vem da definição). Falha o workflow quando o
   contêiner sai com código diferente de 0 e de 3. O 3 é o aviso da atualização das fontes ou de uma compra ou arquivo escaneado que o portal recusou duas vezes
   (contato/leitor_da_noite.py), que o alarme da tarefa parada já manda por e-mail: a rodada terminou e o workflow passa.
   Com --sem-termo-antes-de INSTANTE (o campo "sem_termo_antes_de" do workflow, 24/12/2026), a tarefa sobe com a variável
   LEITOR_DA_NOITE_SEM_TERMO_ANTES_DE e pede de novo a lista de arquivos das compras sem termo de referência cuja lista foi lida antes desse
   instante. Repetir com o mesmo instante só faz o que faltou. A compra que o portal recusa duas vezes não segura a repetição: ela vai para a lista
   recusadas_pelo_portal de documentos_da_compra.contar, e a rodada segue nas outras.
Com --prova-do-par CHAVES (o campo "prova_do_par" do workflow, Decisão 211, 23/12/2026), a tarefa sobe com o comando
`python -m contato.prova_do_par CHAVES` no lugar da leitura: só o par de modelos das decisões, em até 10 decisões já guardadas, sem Portal,
sem site de tribunal e sem gravar. Com --grava, as decisões viram decisões de teste, que ela grava, lê e apaga. Com --simula-recusa, sem
chaves, ela simula a recusa do diário do TCE-MG sem ir ao site e tem de sair com o código 3, que faz o alarme tocar. Ela recusa com qualquer tarefa no cluster e não tem a janela do passo 1, porque leva minutos e não mexe em decisão de verdade.
Saída: o código 0 quando a tarefa terminou com 0 ou 3, e 1 em qualquer recusa, falha ao subir ou outra saída.
Nenhuma escrita no banco acontece aqui: quem grava é o próprio leitor, pela função carga-mapa-compras-banco.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import subprocess
import sys
import time
from collections.abc import Callable
from zoneinfo import ZoneInfo

AGENDAMENTO = "carga-mapa-compras-leitura-imagem"
FAMILIA = "carga-mapa-compras-leitura-imagem"
CLUSTER = "carga-mapa"
REGIAO = "us-east-1"
FUSO = ZoneInfo("America/Sao_Paulo")
EXPRESSAO_CONHECIDA = "cron(30 0 * * ? *)"
INICIOS_AGENDADOS_MIN = (30,)    # minutos desde a meia-noite de Brasília: 00:30
ANTES_DO_INICIO_MIN = 120        # a rodada à mão mais longa que ainda cabe antes do início agendado
DEPOIS_DO_INICIO_MIN = 60        # a rodada agendada leva até 105 min: 00:30 mais 60 é a folga que já existia (01:30)
ESPERA_ENTRE_CONSULTAS_S = 30.0
TEMPO_MAXIMO_S = 7500.0          # o leitor para sozinho aos 6.300 s: a folga cobre subir o contêiner e puxar a imagem
CONTEINER = "leitura-de-imagem"  # o nome do contêiner na definição (carga_mapa/terraform/compras_leitura_de_imagem.tf)
VARIAVEL_DOS_DECRETOS = "LEITOR_DA_NOITE_DECRETOS_AGORA"
VARIAVEL_SEM_TERMO = "LEITOR_DA_NOITE_SEM_TERMO_ANTES_DE"
SEM_TERMO = "--sem-termo-antes-de"
MODULO_DA_PROVA = "contato.prova_do_par"
MAXIMO_DA_PROVA = 10              # o mesmo teto de contato/prova_do_par.py
GRAVA = "--grava"                 # as duas opções de contato/prova_do_par.py, com o mesmo nome aqui e lá
SIMULA_RECUSA = "--simula-recusa"
SAIDAS_BOAS = (0, 3)             # 3: a rodada terminou com aviso das fontes ou de compra na lista das recusadas

Aws = Callable[[list[str]], dict | list | str | None]


class Recusa(RuntimeError):
    """O disparo não deve acontecer agora."""


def na_janela_da_rodada(agora: dt.datetime) -> bool:
    local = agora.astimezone(FUSO)
    minutos = local.hour * 60 + local.minute
    return any((minutos - inicio + ANTES_DO_INICIO_MIN) % 1440 <= ANTES_DO_INICIO_MIN + DEPOIS_DO_INICIO_MIN for inicio in INICIOS_AGENDADOS_MIN)


def aws_de_verdade(argumentos: list[str]) -> dict | list | str | None:
    r = subprocess.run(["aws", *argumentos, "--region", REGIAO, "--output", "json"], capture_output=True, text=True, check=False)
    if r.returncode != 0:
        raise RuntimeError(f"aws {' '.join(argumentos[:2])} falhou: {r.stderr.strip()[:300]}")
    return json.loads(r.stdout) if r.stdout.strip() else None


def alvo_do_agendamento(aws: Aws) -> dict:
    agenda = aws(["scheduler", "get-schedule", "--name", AGENDAMENTO])
    if agenda.get("ScheduleExpression") != EXPRESSAO_CONHECIDA:
        raise Recusa(f"recusado: o agendamento agora é {agenda.get('ScheduleExpression')}, e a janela de recusa foi feita para {EXPRESSAO_CONHECIDA}")
    ecs = (agenda.get("Target") or {}).get("EcsParameters") or {}
    rede = (ecs.get("NetworkConfiguration") or {}).get("awsvpcConfiguration") or {}
    if not ecs.get("TaskDefinitionArn") or not rede.get("Subnets"):
        raise Recusa("o agendamento não trouxe a definição de tarefa ou a rede: nada foi disparado")
    return {"definicao": ecs["TaskDefinitionArn"], "lancamento": ecs.get("LaunchType", "FARGATE"), "rede": rede}


def chaves_da_prova(texto: str) -> list[str]:
    """As chaves do campo prova_do_par, separadas por vírgula ou espaço. Campo só com espaço, repetida ou chave fora do formato recusa."""
    chaves = [c for c in re.split(r"[,\s]+", texto) if c]
    if not 1 <= len(chaves) <= MAXIMO_DA_PROVA or len(set(chaves)) != len(chaves):
        raise Recusa(f"recusado: a prova do par recebe de 1 a {MAXIMO_DA_PROVA} chaves de decisão, sem repetir")
    if not all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,59}", c) for c in chaves):
        raise Recusa("recusado: chave de decisão fora do formato (letras, números e hífen)")
    return chaves


def instante(texto: str) -> str:
    """A data e hora com o fuso, como 2026-12-26T10:00:00-03:00. Sem o fuso, o banco compararia a hora errada, então recusa. A hora que ainda não chegou
    também: a leitura nova ficaria antes dela, e cada repetição do disparo pediria todas as listas de novo."""
    try:
        lido = dt.datetime.fromisoformat(texto.strip())
    except ValueError:
        lido = None
    if lido is None or lido.tzinfo is None:
        raise Recusa(f"recusado: {SEM_TERMO} recebe uma data e hora com o fuso, como 2026-12-26T10:00:00-03:00")
    if lido > dt.datetime.now(dt.UTC):
        raise Recusa(f"recusado: {SEM_TERMO} recebe uma hora que já passou, e {texto.strip()} ainda não chegou")
    return lido.isoformat(timespec="seconds")


def comando_de_subida(alvo: dict, quem: str, decretos: bool = False, prova: list[str] | None = None, sem_termo: str | None = None) -> list[str]:
    rede = alvo["rede"]
    atributos = f"subnets=[{','.join(rede['Subnets'])}],securityGroups=[{','.join(rede.get('SecurityGroups', []))}]," \
                f"assignPublicIp={rede.get('AssignPublicIp', 'DISABLED')}"
    comando = ["ecs", "run-task", "--cluster", CLUSTER, "--task-definition", alvo["definicao"], "--launch-type", alvo["lancamento"],
               "--count", "1", "--network-configuration", f"awsvpcConfiguration={{{atributos}}}", "--started-by", quem[:36]]
    if prova:
        # o comando inteiro é trocado, e não uma variável: numa imagem sem este módulo a tarefa falha, em vez de rodar a leitura inteira
        sobre = {"containerOverrides": [{"name": CONTEINER, "command": ["python", "-m", MODULO_DA_PROVA, *prova]}]}
        comando += ["--overrides", json.dumps(sobre, separators=(",", ":"))]
    elif decretos or sem_termo:
        variaveis = [*([{"name": VARIAVEL_DOS_DECRETOS, "value": "1"}] if decretos else []), *([{"name": VARIAVEL_SEM_TERMO, "value": sem_termo}] if sem_termo else [])]
        comando += ["--overrides", json.dumps({"containerOverrides": [{"name": CONTEINER, "environment": variaveis}]}, separators=(",", ":"))]
    return comando


def disparar(aws: Aws, agora: dt.datetime, quem: str, dormir: Callable[[float], None] = time.sleep,
             relogio: Callable[[], float] = time.monotonic, decretos: bool = False, prova: list[str] | None = None, sem_termo: str | None = None) -> int:
    if prova and (decretos or sem_termo):
        raise Recusa("recusado: a prova do par roda sozinha, sem o campo decretos e sem as listas")
    if not prova and na_janela_da_rodada(agora):
        raise Recusa("recusado: de 22:30 a 01:30 (Brasília) a rodada agendada das 00:30 manda no leitor")
    alvo = alvo_do_agendamento(aws)
    familia = [] if prova else ["--family", FAMILIA]   # a prova olha o cluster inteiro
    rodando = aws(["ecs", "list-tasks", "--cluster", CLUSTER, *familia, "--desired-status", "RUNNING"]) or {}
    if prova and rodando.get("taskArns"):
        raise Recusa(f"recusado: há {len(rodando['taskArns'])} tarefa(s) no cluster {CLUSTER}, e a prova do par só roda com ele parado")
    if rodando.get("taskArns"):
        raise Recusa("recusado: já existe tarefa do leitor da noite rodando, e duas ao mesmo tempo se quebram")
    saida = aws(comando_de_subida(alvo, quem, decretos, prova, sem_termo)) or {}
    if saida.get("failures") or len(saida.get("tasks", [])) != 1:
        raise RuntimeError(f"o ECS não subiu a tarefa: {json.dumps(saida.get('failures'))[:300]}")
    tarefa = saida["tasks"][0]["taskArn"]
    print(f"tarefa subida (uma só): {tarefa}", flush=True)
    fim = relogio() + TEMPO_MAXIMO_S
    simula = prova == [SIMULA_RECUSA]
    while relogio() < fim:
        dormir(ESPERA_ENTRE_CONSULTAS_S)
        t = aws(["ecs", "describe-tasks", "--cluster", CLUSTER, "--tasks", tarefa])["tasks"][0]
        if t.get("lastStatus") == "STOPPED":
            codigos = [c.get("exitCode") for c in t.get("containers", [])]
            print(f"tarefa parou: {t.get('stopCode')} {t.get('stoppedReason', '')[:200]} códigos {codigos}", flush=True)
            if simula:   # a simulação só passa quando sai com o aviso, porque é essa parada que faz o alarme tocar
                print("a recusa simulada " + ("saiu com aviso: confira o e-mail do alarme" if codigos == [3] else "NÃO saiu com o código 3"), flush=True)
                return 0 if codigos == [3] else 1
            if codigos and all(c == 0 for c in codigos):
                return 0
            if codigos and all(c in SAIDAS_BOAS for c in codigos):
                print("a rodada terminou com aviso (código 3), da atualização das fontes ou de compra ou arquivo que o portal recusou duas vezes: o texto está no log "
                      "da tarefa, a lista das compras em recusadas_pelo_portal de documentos_da_compra.contar, e a dos arquivos escaneados em "
                      "recusados_pelo_portal de leitura_de_imagem.contar", flush=True)
                return 0
            return 1
    print("o acompanhamento passou do tempo: a tarefa segue na nuvem, confira o log do grupo /ecs/" + FAMILIA, flush=True)
    return 1


def main(argv: list[str] | None = None) -> int:
    argumentos = list(sys.argv[1:] if argv is None else argv)
    texto_da_prova = sem_termo = None
    if SEM_TERMO in argumentos:
        onde = argumentos.index(SEM_TERMO)
        sem_termo = " ".join(argumentos[onde + 1:onde + 2])
        del argumentos[onde:onde + 2]
    if "--prova-do-par" in argumentos:
        onde = argumentos.index("--prova-do-par")
        texto_da_prova = " ".join(argumentos[onde + 1:onde + 2])
        del argumentos[onde:onde + 2]
    decretos, grava, simula = (o in argumentos for o in ("--decretos", GRAVA, SIMULA_RECUSA))
    nomes = [a for a in argumentos if a not in ("--decretos", GRAVA, SIMULA_RECUSA)]
    quem = (nomes or ["disparo-manual"])[0]
    try:
        if simula and (grava or texto_da_prova is not None):
            raise Recusa("recusado: a recusa simulada roda sozinha, sem chaves e sem a gravação")
        if grava and texto_da_prova is None:
            raise Recusa("recusado: a prova com gravação precisa das chaves no campo prova_do_par")
        extra = {}
        if simula:
            extra = {"prova": [SIMULA_RECUSA]}
        elif texto_da_prova is not None:
            extra = {"prova": [*([GRAVA] if grava else []), *chaves_da_prova(texto_da_prova)]}
        if sem_termo is not None:
            extra["sem_termo"] = instante(sem_termo)
        return disparar(aws_de_verdade, dt.datetime.now(dt.UTC), quem, decretos=decretos, **extra)
    except Recusa as erro:
        print(str(erro), file=sys.stderr)
        return 1
    except RuntimeError as erro:
        print(f"falhou: {erro}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
