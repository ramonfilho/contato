"""O contrato da função do modelo aberto da busca por sentido (carga_mapa/sentido/sentido.py, Decisão 118), sem o modelo nem o torch."""
import base64
import importlib.util
import os
import struct
from pathlib import Path

import pytest

_arq = Path(__file__).resolve().parent.parent / "carga_mapa" / "sentido" / "sentido.py"
_spec = importlib.util.spec_from_file_location("sentido_da_imagem", _arq)
sentido = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sentido)


@pytest.fixture
def pesos(monkeypatch, tmp_path):
    """Um arquivo de pesos de mentira, com 2 rodadas de leitura e um resto, e a lista dos pedaços lidos dele."""
    monkeypatch.setattr(sentido, "PASTA_DO_MODELO", str(tmp_path))
    monkeypatch.setattr(sentido, "BLOCO_DA_LEITURA", 10, raising=False)
    monkeypatch.setattr(sentido, "LEITURAS_JUNTAS", 4, raising=False)
    monkeypatch.setattr(sentido, "_lido_ate", 0, raising=False)
    (tmp_path / "model.safetensors").write_bytes(bytes(87))
    lidos, pread = [], os.pread

    def anota(arquivo, tamanho, onde):
        dados = pread(arquivo, tamanho, onde)
        lidos.append((onde, len(dados)))
        return dados

    monkeypatch.setattr(sentido.os, "pread", anota)
    return lidos


def test_o_toque_carrega_o_modelo_e_nao_calcula_vetor(monkeypatch, pesos):
    carregou = []
    monkeypatch.setattr(sentido, "carregar", lambda: carregou.append(1))
    monkeypatch.setattr(sentido, "vetores", lambda *a, **k: pytest.fail("o toque nao calcula"))
    assert sentido.handler({"toque": "sentido"}, None)["toque"] == "ok" and carregou == [1]


def test_o_primeiro_toque_le_o_arquivo_dos_pesos_inteiro_e_o_segundo_nao_le_de_novo(monkeypatch, pesos, capsys):
    monkeypatch.setattr(sentido, "carregar", lambda: None)
    assert sentido.handler({"toque": "sentido"}, None)["pesos_na_memoria"] is True
    assert sorted(pesos) == [(onde, 10) for onde in range(0, 80, 10)] + [(80, 7)]
    assert "pesos lidos: 87 bytes, completo: True" in capsys.readouterr().out
    pesos.clear()
    assert sentido.handler({"toque": "sentido"}, None)["pesos_na_memoria"] is True
    assert pesos == [] and capsys.readouterr().out == ""


def test_o_aquecimento_que_passa_do_tempo_continua_no_toque_seguinte(monkeypatch, pesos):
    relogio = iter([0.0, 0.0, 61.0, 100.0, 100.0, 100.0])
    monkeypatch.setattr(sentido.time, "perf_counter", lambda: next(relogio))
    assert sentido.aquecer(60.0) is False and sorted(pesos) == [(0, 10), (10, 10), (20, 10), (30, 10)]
    pesos.clear()
    assert sentido.aquecer(60.0) is True and min(pesos) == (40, 10)


def test_o_pedido_nao_espera_o_aquecimento(monkeypatch):
    monkeypatch.setattr(sentido, "aquecer", lambda *a: pytest.fail("quem pede o vetor nao paga a leitura"), raising=False)
    monkeypatch.setattr(sentido, "vetores", lambda textos, tipo: [[0.0] * 768])
    assert sentido.handler({"op": "vetores", "tipo": "query", "textos": ["cafe"]}, None)["ok"] is True


@pytest.mark.parametrize("evento", [
    None, {}, {"op": "outra", "tipo": "query", "textos": ["a"]}, {"op": "vetores", "tipo": "documento", "textos": ["a"]},
    {"op": "vetores", "tipo": "query", "textos": []}, {"op": "vetores", "tipo": "query", "textos": ["  "]},
    {"op": "vetores", "tipo": "query", "textos": ["a"] * 65}, {"op": "vetores", "tipo": "query", "textos": ["a"], "x": 1},
])
def test_o_pedido_fora_do_contrato_volta_com_erro_sem_carregar_o_modelo(monkeypatch, evento):
    monkeypatch.setattr(sentido, "carregar", lambda: pytest.fail("nao carrega"))
    r = sentido.handler(evento, None)
    assert r["ok"] is False and r["erro"]


def test_o_texto_leva_o_prefixo_do_modelo_e_o_vetor_vai_em_float32():
    assert sentido.texto_de_entrada("  cafe   em po ", "query") == "query: cafe em po"
    assert sentido.texto_de_entrada("cafe", "passage") == "passage: cafe"
    assert struct.unpack("<2f", base64.b64decode(sentido.para_base64([0.5, -1.0]))) == (0.5, -1.0)
