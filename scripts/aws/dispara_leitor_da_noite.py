#!/usr/bin/env python3
"""Disparo à mão do leitor da noite (python -m contato.leitor_da_noite), uma vez, sem o login de administrador.

O workflow .github/workflows/leitor-da-noite-manual.yml chama este programa com o papel da publicação (OIDC, só na main).
Entrada: nenhuma (o workflow não tem campo). O programa lê o agendamento das 00:30 (carga-mapa-compras-leitura-imagem).
O que acontece, nesta ordem:
1- Recusa entre 00:15 e 01:30 no horário de Brasília, a janela da rodada agendada e da folga dela.
2- Lê do agendamento a definição de tarefa, o tipo de lançamento e a rede. As variáveis de ambiente do leitor moram na
   definição de tarefa, então a rodada à mão sobe com as mesmas que a das 00:30 sobe, sem copiar valor nenhum.
3- Recusa se já há tarefa dessa definição rodando (a rodada agendada, ou uma à mão que escapou da trava do workflow).
4- Sobe UMA tarefa (ecs run-task) e acompanha até ela parar. Falha o workflow quando o contêiner sai com código diferente de 0.
Saída: o código 0 quando a tarefa terminou com 0, e 1 em qualquer recusa, falha ao subir ou saída diferente de 0.
Nenhuma escrita no banco acontece aqui: quem grava é o próprio leitor, pela função carga-mapa-compras-banco.
"""
from __future__ import annotations

import datetime as dt
import json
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
JANELA_INICIO_MIN = 15           # 00:15
JANELA_FIM_MIN = 90              # 01:30
ESPERA_ENTRE_CONSULTAS_S = 30.0
TEMPO_MAXIMO_S = 7500.0          # o leitor para sozinho aos 6.300 s: a folga cobre subir o contêiner e puxar a imagem

Aws = Callable[[list[str]], dict | list | str | None]


class Recusa(RuntimeError):
    """O disparo não deve acontecer agora."""


def na_janela_da_rodada(agora: dt.datetime) -> bool:
    local = agora.astimezone(FUSO)
    minutos = local.hour * 60 + local.minute
    return JANELA_INICIO_MIN <= minutos <= JANELA_FIM_MIN


def aws_de_verdade(argumentos: list[str]) -> dict | list | str | None:
    r = subprocess.run(["aws", *argumentos, "--region", REGIAO, "--output", "json"], capture_output=True, text=True, check=False)
    if r.returncode != 0:
        raise RuntimeError(f"aws {' '.join(argumentos[:2])} falhou: {r.stderr.strip()[:300]}")
    return json.loads(r.stdout) if r.stdout.strip() else None


def alvo_do_agendamento(aws: Aws) -> dict:
    agenda = aws(["scheduler", "get-schedule", "--name", AGENDAMENTO])
    ecs = (agenda.get("Target") or {}).get("EcsParameters") or {}
    rede = (ecs.get("NetworkConfiguration") or {}).get("awsvpcConfiguration") or {}
    if not ecs.get("TaskDefinitionArn") or not rede.get("Subnets"):
        raise Recusa("o agendamento não trouxe a definição de tarefa ou a rede: nada foi disparado")
    return {"definicao": ecs["TaskDefinitionArn"], "lancamento": ecs.get("LaunchType", "FARGATE"), "rede": rede}


def comando_de_subida(alvo: dict, quem: str) -> list[str]:
    rede = alvo["rede"]
    atributos = f"subnets=[{','.join(rede['Subnets'])}],securityGroups=[{','.join(rede.get('SecurityGroups', []))}]," \
                f"assignPublicIp={rede.get('AssignPublicIp', 'DISABLED')}"
    return ["ecs", "run-task", "--cluster", CLUSTER, "--task-definition", alvo["definicao"], "--launch-type", alvo["lancamento"],
            "--count", "1", "--network-configuration", f"awsvpcConfiguration={{{atributos}}}", "--started-by", quem[:36]]


def disparar(aws: Aws, agora: dt.datetime, quem: str, dormir: Callable[[float], None] = time.sleep,
             relogio: Callable[[], float] = time.monotonic) -> int:
    if na_janela_da_rodada(agora):
        raise Recusa("recusado: entre 00:15 e 01:30 (Brasília) a rodada agendada das 00:30 manda no leitor")
    alvo = alvo_do_agendamento(aws)
    rodando = aws(["ecs", "list-tasks", "--cluster", CLUSTER, "--family", FAMILIA, "--desired-status", "RUNNING"]) or {}
    if rodando.get("taskArns"):
        raise Recusa("recusado: já existe tarefa do leitor da noite rodando, e duas ao mesmo tempo se quebram")
    saida = aws(comando_de_subida(alvo, quem)) or {}
    if saida.get("failures") or len(saida.get("tasks", [])) != 1:
        raise RuntimeError(f"o ECS não subiu a tarefa: {json.dumps(saida.get('failures'))[:300]}")
    tarefa = saida["tasks"][0]["taskArn"]
    print(f"tarefa subida (uma só): {tarefa}", flush=True)
    fim = relogio() + TEMPO_MAXIMO_S
    while relogio() < fim:
        dormir(ESPERA_ENTRE_CONSULTAS_S)
        t = aws(["ecs", "describe-tasks", "--cluster", CLUSTER, "--tasks", tarefa])["tasks"][0]
        if t.get("lastStatus") == "STOPPED":
            codigos = [c.get("exitCode") for c in t.get("containers", [])]
            print(f"tarefa parou: {t.get('stopCode')} {t.get('stoppedReason', '')[:200]} códigos {codigos}", flush=True)
            return 0 if codigos and all(c == 0 for c in codigos) else 1
    print("o acompanhamento passou do tempo: a tarefa segue na nuvem, confira o log do grupo /ecs/" + FAMILIA, flush=True)
    return 1


def main(argv: list[str] | None = None) -> int:
    quem = (argv or sys.argv[1:] or ["disparo-manual"])[0]
    try:
        return disparar(aws_de_verdade, dt.datetime.now(dt.UTC), quem)
    except Recusa as erro:
        print(str(erro), file=sys.stderr)
        return 1
    except RuntimeError as erro:
        print(f"falhou: {erro}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
