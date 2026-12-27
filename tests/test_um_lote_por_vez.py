"""A carga feita à mão roda um lote por vez (13/12/2026): os quatro programas de ondas e o DestinoLambda.

O incidente de 12/12/2026: oito cadeias de 500 linhas ao mesmo tempo levaram o banco a 16 conexões e ao reinício.
Os testes tentam quebrar a regra de três jeitos: pedindo mais de um lote na linha de comando, chamando a função de
várias linhas de execução ao mesmo tempo, e abrindo um segundo programa enquanto o primeiro está no banco."""
from __future__ import annotations

import importlib
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from contato import tce_mg, um_lote_por_vez

RAIZ = Path(__file__).resolve().parents[1]
ANALISES = RAIZ / "analises"
PROGRAMAS = {
    "tce_mg_carga_em_ondas": ("--trabalhadores", ["pasta", "--anos", "2024"]),
    "tce_mg_comparacao_em_ondas": ("--simultaneas", ["estado.json"]),
    "recalculo_marcas_em_ondas": ("--pistas", ["estado.json"]),
    "recalculo_dos_termos_novos": ("--pistas", ["estado.json"]),
}


def programa(nome: str):
    if str(ANALISES) not in sys.path:
        sys.path.insert(0, str(ANALISES))
    return importlib.import_module(nome)


@pytest.fixture
def trava(tmp_path, monkeypatch):
    caminho = tmp_path / "carga_a_mao.trava"
    monkeypatch.setenv(um_lote_por_vez.VARIAVEL_DA_TRAVA, str(caminho))
    return caminho


def test_o_tipo_da_opcao_aceita_um_e_recusa_o_resto():
    assert um_lote_por_vez.LOTES_AO_MESMO_TEMPO == 1
    assert um_lote_por_vez.um_so("1") == 1
    for pedido in ("0", "2", "6", "8"):
        with pytest.raises(Exception, match="um lote por vez"):
            um_lote_por_vez.um_so(pedido)


@pytest.mark.parametrize("nome", sorted(PROGRAMAS))
def test_o_programa_nasce_com_um_lote_e_recusa_mais_de_um_antes_de_chamar(nome, monkeypatch, capsys, trava):
    opcao, argumentos = PROGRAMAS[nome]
    texto = (ANALISES / f"{nome}.py").read_text(encoding="utf-8")
    assert re.search(rf'"{opcao}", type=um_lote_por_vez\.um_so, default=1\)', texto)

    def proibido(*args, **kwargs):
        raise AssertionError("o programa chamou a nuvem antes de recusar o pedido")

    monkeypatch.setattr(subprocess, "run", proibido)
    with pytest.raises(SystemExit) as saida:
        programa(nome).main([*argumentos, opcao, "6"])
    assert saida.value.code == 2
    assert "um lote por vez" in capsys.readouterr().err


def test_as_chamadas_dos_tres_caminhos_nunca_estao_no_banco_ao_mesmo_tempo(monkeypatch, tmp_path, trava):
    """Doze linhas de execução chamam ao mesmo tempo, pelos três caminhos, e a nuvem vê uma chamada por vez."""
    conta = {"dentro": 0, "maximo": 0, "chamadas": 0}
    guarda = threading.Lock()

    def nuvem(comando, **kwargs):
        with guarda:
            conta["dentro"] += 1
            conta["chamadas"] += 1
            conta["maximo"] = max(conta["maximo"], conta["dentro"])
        time.sleep(0.02)
        Path(comando[-1]).write_text(json.dumps({"ok": True, "resultado": {"linhas": []}}), encoding="utf-8")
        with guarda:
            conta["dentro"] -= 1
        return subprocess.CompletedProcess(comando, 0, "", "")

    monkeypatch.setattr(subprocess, "run", nuvem)
    funcao = programa("tce_mg_carga_em_ondas").Funcao("agentes", "us-east-1", "funcao")
    invocar = programa("recalculo_marcas_em_ondas").invocar
    pasta_do_destino = tmp_path / "destino"
    pasta_do_destino.mkdir()
    destino = tce_mg.DestinoLambda(pasta=pasta_do_destino)
    falhas: list[BaseException] = []

    def roda(chamada):
        try:
            chamada()
        except BaseException as erro:  # noqa: BLE001 - a falha de qualquer linha reprova o teste
            falhas.append(erro)

    chamadas = [lambda: funcao.pedir("consulta.ler", {"sql": "SELECT 1"})] * 6
    chamadas += [lambda: invocar(tmp_path, "agentes", "funcao", {"op": "consulta.ler"}, 5)] * 5
    chamadas += [lambda: destino.pedir("consulta.ler", {"sql": "SELECT 1"})]
    grupo = [threading.Thread(target=roda, args=(chamada,)) for chamada in chamadas]
    for linha in grupo:
        linha.start()
    for linha in grupo:
        linha.join(timeout=30)
    assert not falhas
    assert conta["chamadas"] == 12
    assert conta["maximo"] == 1


def test_o_segundo_programa_espera_enquanto_o_primeiro_esta_no_banco(trava):
    tenta = ("import fcntl, sys\n"
             "arquivo = open(sys.argv[1], 'a')\n"
             "try:\n"
             "    fcntl.flock(arquivo, fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
             "    print('livre')\n"
             "except BlockingIOError:\n"
             "    print('ocupada')\n")

    def outro_programa() -> str:
        return subprocess.run([sys.executable, "-c", tenta, str(trava)], capture_output=True, text=True,
                              check=True).stdout.strip()

    with um_lote_por_vez.a_vez():
        assert outro_programa() == "ocupada"
    assert outro_programa() == "livre"


def test_a_vez_e_solta_quando_a_chamada_termina_em_erro(trava):
    with pytest.raises(RuntimeError):
        with um_lote_por_vez.a_vez():
            raise RuntimeError("a chamada falhou")
    with um_lote_por_vez.a_vez():
        pass
