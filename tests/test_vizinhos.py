"""Um teste não mexe no vizinho que roda no mesmo processo (tests/vizinhos.py, 25/12/2026)."""
from __future__ import annotations

import ast
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from carga_mapa import rodada
from tests import vizinhos

PASTA = Path(__file__).parent


def test_a_pausa_trocada_so_vale_para_o_programa_em_teste(monkeypatch):
    """Um vizinho que dorme sem parar, como a linha de execução do Spark, não entra na lista de pausas."""
    pausas, voltas, acabou, falhas = [], [], threading.Event(), []

    def vizinho():
        while not acabou.is_set():
            time.sleep(0.001)
            voltas.append(1)
    linha = threading.Thread(target=vizinho)
    linha.start()
    try:
        monkeypatch.setattr(rodada, "time", vizinhos.TempoDoModulo(sleep=pausas.append))

        def recusa_uma_vez():
            time.sleep(0.05)
            if not falhas:
                falhas.append(1)
                raise RuntimeError("connection refused")
            return "passou"
        assert rodada.tentar(recusa_uma_vez, "x") == "passou"
    finally:
        acabou.set()
        linha.join()
    assert pausas == [2.0] and len(voltas) > 5 and rodada.time.monotonic is time.monotonic


def test_quem_o_programa_largou_termina_antes_do_teste_seguinte():
    feitos, comecou = [], threading.Event()
    largada, aberta = ThreadPoolExecutor(1), ThreadPoolExecutor(1)
    try:
        aberta.submit(int).result()                                                    # fica à espera de trabalho, e ninguém espera por ela
        largada.submit(lambda: comecou.set() or time.sleep(0.2) or feitos.append(1))
        largada.shutdown(wait=False)
        assert comecou.wait(5) and feitos == [] and len(vizinhos.largadas()) == 1
        inicio = time.monotonic()
        vizinhos.esperar_quem_ficou()
        assert feitos == [1] and vizinhos.largadas() == [] and time.monotonic() - inicio < 2
    finally:
        aberta.shutdown()


def trocas_no_processo_inteiro(codigo: str) -> list[int]:
    """As linhas em que setattr troca um nome do módulo time: setattr(programa.time, ...), setattr(time, ...) ou setattr("time.sleep", ...)."""
    achadas = []
    for no in ast.walk(ast.parse(codigo)):
        if isinstance(no, ast.Call) and isinstance(no.func, ast.Attribute) and no.func.attr == "setattr" and no.args:
            alvo = ast.unparse(no.args[0]).strip("'\"")
            if alvo == "time" or alvo.endswith(".time") and len(no.args) == 3 or alvo.startswith("time.") or ".time." in alvo:
                achadas.append(no.lineno)
    return achadas


def test_nenhum_teste_troca_o_relogio_do_processo_inteiro():
    assert {a.name: e for a in sorted(PASTA.glob("*.py")) if (e := trocas_no_processo_inteiro(a.read_text(encoding="utf-8")))} == {}
    for ruim in ("m.setattr(rodada.time, 'sleep', f)", "m.setattr(time, 'sleep', f)", "m.setattr('time.sleep', f)", "m.setattr('contato.x.time.sleep', f)"):
        assert trocas_no_processo_inteiro(ruim) == [1], ruim
    assert trocas_no_processo_inteiro("m.setattr(rodada, 'time', TempoDoModulo(sleep=f))") == []
