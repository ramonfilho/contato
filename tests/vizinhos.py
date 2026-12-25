"""Dois cuidados para um teste não mexer no vizinho que roda no mesmo processo (25/12/2026).

Para que serve: o GitHub roda vários arquivos no mesmo processo, e o que um teste deixa ligado aparece na conta do outro, por acaso.
1- TempoDoModulo: o módulo time visto só pelo programa em teste. Trocar o time.sleep do próprio módulo time troca o de todo mundo, e a linha de execução que
   o Spark deixa ligada dorme por ele. Em 25/12/2026 ela encheu a lista de pausas de um teste e travou o GitHub por mais de 35 minutos.
2- esperar_quem_ficou: a fila de linhas de execução que o programa larga sem esperar (shutdown(wait=False)) ainda pode chamar o que o teste seguinte trocou. O
   conftest chama isto no fim de cada teste, antes de as trocas dele serem desfeitas."""
from __future__ import annotations

import threading
import time


class TempoDoModulo:
    """monkeypatch.setattr(programa, "time", TempoDoModulo(sleep=pausas.append)): o que não foi trocado continua o de verdade."""

    def __init__(self, **trocas) -> None:
        self.__dict__.update(trocas)

    def __getattr__(self, nome: str):
        return getattr(time, nome)


def largadas() -> list[threading.Thread]:
    """As linhas de execução de fila já encerrada. A fila que continua aberta, à espera de trabalho, não conta."""
    achadas = []
    for linha in threading.enumerate():
        if getattr(getattr(linha, "_target", None), "__module__", "") != "concurrent.futures.thread":
            continue
        fila = linha._args[0]()                     # a fila dona da linha, ou None quando ninguém mais a segura
        if fila is None or fila._shutdown:
            achadas.append(linha)
    return achadas


def esperar_quem_ficou(limite_s: float = 5.0) -> None:
    fim = time.monotonic() + limite_s
    for linha in largadas():
        linha.join(max(0.0, fim - time.monotonic()))
