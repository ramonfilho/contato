"""O contrato da função do modelo aberto da busca por sentido (carga_mapa/sentido/sentido.py, Decisão 118), sem o modelo nem o torch."""
import base64
import importlib.util
import os
import struct
import threading
from pathlib import Path

import pytest

from tests.vizinhos import TempoDoModulo

_arq = Path(__file__).resolve().parent.parent / "carga_mapa" / "sentido" / "sentido.py"
_spec = importlib.util.spec_from_file_location("sentido_da_imagem", _arq)
sentido = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sentido)


@pytest.fixture(autouse=True)
def pesos(monkeypatch, tmp_path):
    """Um arquivo de pesos de mentira, de 8 blocos e um resto, num container novo, e a lista dos pedaços lidos dele."""
    monkeypatch.setattr(sentido, "PASTA_DO_MODELO", str(tmp_path))
    monkeypatch.setattr(sentido, "BLOCO_DA_LEITURA", 10)
    monkeypatch.setattr(sentido, "_leitura", None)
    (tmp_path / sentido.ARQUIVO_DOS_PESOS).write_bytes(bytes(87))
    lidos, pread = [], os.pread

    def anota(arquivo, tamanho, onde):
        dados = pread(arquivo, tamanho, onde)
        lidos.append((onde, len(dados)))
        return dados
    monkeypatch.setattr(sentido.os, "pread", anota)
    return lidos


def test_o_toque_le_os_pesos_inteiros_uma_vez_e_o_seguinte_nao_le_de_novo(monkeypatch, pesos, capsys):
    monkeypatch.setattr(sentido, "vetores", lambda textos, tipo: None)
    assert sentido.handler({"toque": "sentido"}, None)["pesos_lidos"] is True
    assert sorted(pesos) == [(onde, 10) for onde in range(0, 80, 10)] + [(80, 7)] and "87 de 87 bytes" in capsys.readouterr().out
    pesos.clear()
    assert sentido.handler({"toque": "sentido"}, None)["pesos_lidos"] is True and pesos == []


def test_o_pedido_nao_espera_a_leitura_e_o_toque_espera_so_o_combinado(monkeypatch):
    solta = threading.Event()
    monkeypatch.setattr(sentido, "ler_os_pesos", lambda: solta.wait(20))
    monkeypatch.setattr(sentido, "ESPERA_DA_LEITURA_S", 0.01)
    monkeypatch.setattr(sentido, "vetores", lambda textos, tipo: [[0.0] * sentido.DIMENSOES])
    leitura = sentido.comecar_a_leitura()              # a que a cópia começa sozinha quando sobe
    assert sentido.handler({"op": "vetores", "tipo": "query", "textos": ["cafe"]}, None)["ok"] is True and leitura.is_alive()
    assert sentido.handler({"toque": "sentido"}, None)["pesos_lidos"] is False      # continua no toque seguinte
    solta.set()
    leitura.join(20)
    assert sentido.handler({"toque": "sentido"}, None)["pesos_lidos"] is True and sentido.comecar_a_leitura() is leitura


def test_a_leitura_que_falha_nao_derruba_o_toque(monkeypatch, capsys):
    monkeypatch.setattr(sentido, "ARQUIVO_DOS_PESOS", "nao-existe")
    monkeypatch.setattr(sentido, "vetores", lambda textos, tipo: None)
    assert sentido.handler({"toque": "sentido"}, None)["toque"] == "ok" and "pesos nao lidos: FileNotFoundError" in capsys.readouterr().out


def test_o_toque_calcula_segura_a_copia_e_diz_o_nome_dela(monkeypatch):
    calculou, dormiu = [], []
    monkeypatch.setattr(sentido, "ler_os_pesos", lambda: None)
    monkeypatch.setattr(sentido, "vetores", lambda textos, tipo: calculou.append((textos, tipo)))
    monkeypatch.setattr(sentido, "time", TempoDoModulo(sleep=dormiu.append))
    r = sentido.handler({"toque": "sentido", "segura_ms": 400}, None)
    assert r["toque"] == "ok" and r["copia"] == sentido._copia and len(r["copia"]) == 12 and calculou == [([sentido.TEXTO_DO_TOQUE], "query")]
    assert len(dormiu) == 1 and 0.3 < dormiu[0] <= 0.4
    assert sentido.handler({"toque": "sentido"}, None)["toque"] == "ok" and len(dormiu) == 1      # sem segura_ms, não segura
    sentido.handler({"toque": "sentido", "segura_ms": 60000}, None)
    assert len(dormiu) == 1                                                                      # acima do máximo também não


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
