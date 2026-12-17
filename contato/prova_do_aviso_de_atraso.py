"""A prova real do aviso de visita atrasada no chat do Escritório (17/12/2026), para uma sessão rodar depois.

    python -m contato.prova_do_aviso_de_atraso --instancia venda              atrasa, confere pelo lembrete e devolve
    python -m contato.prova_do_aviso_de_atraso --instancia venda --liga       atrasa e deixa assim, para ver no chat
    python -m contato.prova_do_aviso_de_atraso --instancia venda --desliga    devolve o estado e os avisos guardados

É o item (d) do critério de fecho do item 7 do Sistema de captação, que o Ramon aprovou em 17/12/2026: o aviso de que
a rotina do Mac parou aparece no chat num teste real.

Entrada: o estado local da visita do Mac (~/sistemas/<instancia>/tce_mg/estado.json), o arquivo de avisos que o lembrete
do chat lê (~/.claude/avisos/ativos.json) e o próprio lembrete (~/.claude/hooks/lembrete_turno.py).
O que acontece:
1- liga: guarda uma cópia exata dos dois arquivos em ~/sistemas/<instancia>/tce_mg/prova_do_aviso/, põe a última visita
   completa DIAS_SEM_VISITA_NO_CHAT + 1 dias para trás (hoje, 3 dias), com a visita sem parada, e grava o aviso pelo
   mesmo código da rotina do Mac (grava_aviso). Recusa quando já há uma prova ligada, para a cópia boa nunca ser
   trocada pela atrasada, e quando a tarefa do Mac está carregada no launchd, porque ela regravaria os dois arquivos no
   meio da prova.
2- confere: chama a função do lembrete que monta as linhas do chat (avisos_do_escritorio) com o arquivo de avisos, e a
   prova passa quando uma das linhas diz que a última visita foi há 3 dias.
3- desliga: devolve os dois arquivos byte a byte, como estavam antes do liga (o que não existia volta a não existir), e
   apaga a cópia.
Sem opção, os três passos rodam juntos, e o desliga roda mesmo quando o confere falha. Com --liga, a prova fica ligada
até o --desliga, e a mensagem seguinte do Ramon no chat do Escritório traz o aviso, que é a parte do chat da prova.
Saída: um JSON com as linhas que o lembrete montou e o resultado. Nada aqui fala com a nuvem nem com o site.
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from contato.fonte_fechada import DIAS_SEM_VISITA_NO_CHAT
from contato.jobs import tce_download

LEMBRETE = Path.home() / ".claude/hooks/lembrete_turno.py"
TAREFA = "com.bringdata.{instancia}-tce-download"
NAO_EXISTIA = ".nao_existia"


class ProvaRecusada(RuntimeError):
    """A prova não pode começar ou terminar. O texto diz por quê."""


def _guarda(pasta: Path) -> Path:
    return pasta / "prova_do_aviso"


def tarefa_carregada(instancia: str) -> bool:
    """True quando a tarefa do Mac está no launchd do usuário, porque aí ela pode rodar no meio da prova."""
    r = subprocess.run(["launchctl", "print", f"gui/{os.getuid()}/{TAREFA.format(instancia=instancia)}"],
                       capture_output=True, text=True, check=False)
    return r.returncode == 0


def liga(pasta: Path, avisos: Path, hoje: dt.date, instancia: str = "venda") -> dict:
    guarda = _guarda(pasta)
    if guarda.exists():
        raise ProvaRecusada(f"já há uma prova ligada, com a cópia em {guarda}: rode --desliga antes")
    if tarefa_carregada(instancia):
        raise ProvaRecusada("a tarefa do Mac está carregada no launchd e regravaria os arquivos no meio da prova")
    guarda.mkdir(parents=True)
    for arquivo in (pasta / "estado.json", avisos):
        copia = guarda / arquivo.name
        if arquivo.exists():
            shutil.copy2(arquivo, copia)
        else:
            (guarda / (arquivo.name + NAO_EXISTIA)).touch()
    (guarda / "caminhos.json").write_text(json.dumps({"estado": str(pasta / "estado.json"), "avisos": str(avisos)}),
                                          encoding="utf-8")
    st = tce_download.carrega_estado(pasta)
    st["ultima_visita"] = (hoje - dt.timedelta(days=DIAS_SEM_VISITA_NO_CHAT + 1)).isoformat()
    st["situacao"], st["motivo"] = "sem_arquivo_novo", ""
    st.pop("envio", None)  # o envio parado também sai no lugar do atraso, e a prova é só do atraso
    tce_download.grava_estado(pasta, st)
    return tce_download.grava_aviso(st, caminho=avisos)


def confere(avisos: Path, lembrete: Path = LEMBRETE) -> list[str]:
    """As linhas que o lembrete do chat monta agora, pelo código dele, com o arquivo de avisos da prova."""
    if not lembrete.is_file():
        raise ProvaRecusada(f"o lembrete do chat não está em {lembrete}")
    spec = importlib.util.spec_from_file_location("lembrete_turno_da_prova", lembrete)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    modulo.AVISOS = str(avisos)
    return list(modulo.avisos_do_escritorio({}))


def desliga(pasta: Path) -> None:
    guarda = _guarda(pasta)
    if not guarda.exists():
        raise ProvaRecusada("não há prova ligada")
    caminhos = json.loads((guarda / "caminhos.json").read_text(encoding="utf-8"))
    for original in (Path(caminhos["estado"]), Path(caminhos["avisos"])):
        if (guarda / (original.name + NAO_EXISTIA)).exists():
            original.unlink(missing_ok=True)
        else:
            shutil.copy2(guarda / original.name, original)
    shutil.rmtree(guarda)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m contato.prova_do_aviso_de_atraso", description=__doc__.splitlines()[0])
    p.add_argument("--instancia", required=True, choices=("venda", "partido"))
    modo = p.add_mutually_exclusive_group()
    modo.add_argument("--liga", action="store_true", help="atrasa e deixa assim, para ver o aviso no chat")
    modo.add_argument("--desliga", action="store_true", help="devolve os dois arquivos como estavam")
    p.add_argument("--lembrete", type=Path, default=LEMBRETE, help="o lembrete do chat que monta as linhas")
    a = p.parse_args(argv)
    pasta, avisos, hoje = tce_download.pasta_base(a.instancia), tce_download.AVISOS, tce_download.hoje()
    saida: dict = {"estado": str(pasta / "estado.json"), "avisos": str(avisos)}
    try:
        if a.desliga:
            desliga(pasta)
            saida["resultado"] = "desligada: os dois arquivos voltaram como estavam"
        else:
            liga(pasta, avisos, hoje, a.instancia)
            try:
                saida["linhas"] = confere(avisos, a.lembrete)
            finally:
                if not a.liga:
                    desliga(pasta)
            dias = f"há {DIAS_SEM_VISITA_NO_CHAT + 1} dias"
            saida["passou"] = any(dias in linha for linha in saida["linhas"])
            saida["resultado"] = ("ligada: a próxima mensagem no chat do Escritório traz o aviso, e --desliga devolve"
                                  if a.liga else "feita: os dois arquivos voltaram como estavam")
    except ProvaRecusada as erro:
        saida["resultado"] = f"recusada: {erro}"
        print(json.dumps(saida, ensure_ascii=False, indent=1))
        return 2
    print(json.dumps(saida, ensure_ascii=False, indent=1))
    return 0 if saida.get("passou", True) else 1


if __name__ == "__main__":
    sys.exit(main())
