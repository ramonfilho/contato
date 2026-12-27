"""O aviso de lentidão do sistema de compras, que chega antes da reclamação (27/12/2026).

Para que serve: Ramon, 27/12/2026, às 11:03: "Isso tem que ser escalável de forma que, quando gerarmos n cadastros para n secretarias, não trave e só
fiquemos sabendo depois, com reclamações de lentidão e etc." Os alarmes de antes só tocavam com erro. A página que levava 8 segundos e abria não avisava ninguém.
Quem usa: a tela (contato/tela_do_piloto.py) anota a página lenta, e a função que acorda as cópias de 5 em 5 minutos (contato/lambdas/compras_copia.py) lê o que
foi anotado e manda o e-mail pelo tópico dos avisos (carga_mapa/terraform/alerta.tf). Nenhum relógio, nenhum alarme e nenhuma função nasce por causa dele.
O que consome: o registro da tela e o da função do banco no CloudWatch, que já existem.
Como se prova: tests/test_aviso_de_lentidao.py.

Entrada: as linhas "[pagina-lenta]" que a tela escreve quando um pedido em que a pessoa espera passa de LIMITE_S, e as "[conexao] o teto estava cheio" que a função
do banco escreve quando a consulta espera vaga (contato/conexao_da_funcao.py).
O que acontece: a cada chamada ele olha os últimos 5 minutos fechados no relógio. Se houve página lenta ou espera por vaga, e nos 30 minutos anteriores não
houve nenhuma das duas, ele manda um e-mail. A lentidão que continua não manda outro, e a que volta depois de 30 minutos quietos manda.
Saída: o e-mail, em português, com quantas páginas, quais e a pior. Se a leitura ou o envio falhar, a linha "[aviso-de-lentidao]" diz o motivo, e as cópias
continuam acordadas.
"""
from __future__ import annotations

import collections
import json
import os
import re
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from contato.porta_do_cpf import para_o_log

# O Ramon não aceita mais de 3 segundos de espera. A pessoa espera o tempo da função mais o caminho até ela: em 574 pedidos de 27/12/2026 o caminho levou 0,16 s
# na metade e até 0,26 em 9 de cada 10.
LIMITE_S = 2.7
JANELA_S, QUIETO_S = 300, 1800
MARCA, ESPERA = "[pagina-lenta]", "o teto estava cheio: esperou"
VARIAVEL_DO_TOPICO = "CONTATO_TOPICO_DO_ALERTA"
REGISTROS = ("/aws/lambda/carga-mapa-compras-tela", "/aws/lambda/carga-mapa-compras-banco")
# o que a página pergunta sozinha, com a pessoa já usando o que está na tela
POR_TRAS = frozenset({"conferir", "nomes", "relacoes", "de_fora", "outros_orgaos"})
TELAS = {"/entrar": "Entrada", "/inicio": "Início", "/processos": "Processos de compra", "/pedido": "Novo pedido", "/compras-parecidas": "Compras parecidas",
         "/fornecedores": "Fornecedores", "/busca": "Busca geral", "/usuarios": "Usuários"}
# o assunto do SNS só aceita letra sem acento
ASSUNTO_LENTO, ASSUNTO_CHEIO = "Sistema de compras de Contagem lento agora", "Sistema de compras de Contagem perto do limite de uso"
BRASILIA = timezone(timedelta(hours=-3))


def anotar(rota: str, acao: str, segundos: float) -> None:
    """A tela chama depois de cada pedido. Só o nome da tela vai ao registro: o texto que a pessoa procurou fica fora."""
    if segundos > LIMITE_S and rota in TELAS and acao not in POR_TRAS:
        print(f"{MARCA} {json.dumps({'tela': TELAS[rota], 's': round(segundos, 2)}, ensure_ascii=False)}", flush=True)


def _ler_do_registro(inicio: float, fim: float) -> list[tuple[float, str]]:
    import boto3  # só existe na nuvem
    registro, linhas = boto3.client("logs"), []
    for grupo in REGISTROS:
        for pagina in registro.get_paginator("filter_log_events").paginate(logGroupName=grupo, startTime=int(inicio * 1000), endTime=int(fim * 1000) - 1,
                                                                           filterPattern=f'?"{MARCA}" ?"{ESPERA}"'):
            linhas += [(e["timestamp"] / 1000, e["message"]) for e in pagina["events"]]
    return linhas


def _mandar(assunto: str, corpo: str) -> None:
    import boto3  # só existe na nuvem
    boto3.client("sns").publish(TopicArn=os.environ[VARIAVEL_DO_TOPICO], Subject=assunto, Message=corpo)


def _virgula(segundos: float) -> str:
    return f"{segundos:.1f}".replace(".", ",")


def email(linhas: list[str], inicio: float) -> tuple[str, str]:
    """O assunto e o texto do aviso, com o que foi anotado nos 5 minutos que começam em `inicio`."""
    lentas = [json.loads(x[x.index(MARCA) + len(MARCA):]) for x in linhas if MARCA in x]
    esperas = [float(m[1]) for x in linhas if (m := re.search(re.escape(ESPERA) + r" ([\d.]+) s", x))]
    de, ate = (datetime.fromtimestamp(t, BRASILIA) for t in (inicio, inicio + JANELA_S))
    como = "ficou lento" if lentas else "chegou perto do limite de uso"
    partes = [f"O sistema de compras de Contagem {como} entre {de:%H:%M} e {ate:%H:%M} de {de:%d/%m/%Y}."]
    if lentas:
        telas = ", ".join(f"{nome} ({n})" for nome, n in collections.Counter(x["tela"] for x in lentas).most_common())
        quantas = "1 página passou" if len(lentas) == 1 else f"{len(lentas)} páginas passaram"
        partes.append(f"{quantas} de 3 segundos, e a mais demorada levou {_virgula(max(x['s'] for x in lentas))}. As telas: {telas}.")
    if esperas:
        quantas = "1 consulta esperou" if len(esperas) == 1 else f"{len(esperas)} consultas esperaram"
        partes.append(f"{quantas} uma vaga no banco de dados, porque todas estavam ocupadas. A maior espera foi de {_virgula(max(esperas))} segundos.")
    partes.append("Tem mais gente usando do que o sistema atende de uma vez." if esperas else "Nenhuma consulta esperou vaga no banco, então a causa provável é uma consulta pesada.")
    partes.append("Se continuar assim, este e-mail não se repete. Ele volta a sair quando acontecer de novo depois de 30 minutos normais.")
    return ASSUNTO_LENTO if lentas else ASSUNTO_CHEIO, "\n\n".join(partes)


def conferir(agora: Callable[[], float] = time.time, ler: Callable[[float, float], list[tuple[float, str]]] = _ler_do_registro,
             mandar: Callable[[str, str], None] = _mandar) -> dict[str, Any]:
    """Nunca levanta: quem chama também acorda as cópias, e o aviso não pode derrubar esse trabalho."""
    if VARIAVEL_DO_TOPICO not in os.environ:
        return {"aviso": "sem o tópico no ambiente"}
    fim = agora() // JANELA_S * JANELA_S
    inicio = fim - JANELA_S
    try:
        linhas = ler(inicio - QUIETO_S, fim)
        novas = [x for t, x in linhas if t >= inicio]
        mandou = bool(novas) and len(novas) == len(linhas)
        if mandou:
            mandar(*email(novas, inicio))
        resultado: dict[str, Any] = {"nos_5_minutos": len(novas), "nos_30_antes": len(linhas) - len(novas), "mandou": mandou}
    except Exception as erro:  # noqa: BLE001 - a falha vai ao registro, e o próximo toque tenta de novo
        resultado = {"erro": para_o_log(f"{type(erro).__name__}: {erro}")[:200]}
    print(f"[aviso-de-lentidao] {json.dumps(resultado, ensure_ascii=False)}", flush=True)
    return resultado
