"""O contrato da função do modelo aberto da busca por sentido (carga_mapa/sentido/sentido.py, Decisão 118), sem o modelo nem o torch."""
import base64
import importlib.util
import struct
from pathlib import Path

import pytest

_arq = Path(__file__).resolve().parent.parent / "carga_mapa" / "sentido" / "sentido.py"
_spec = importlib.util.spec_from_file_location("sentido_da_imagem", _arq)
sentido = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sentido)


def test_o_toque_calcula_segura_a_copia_e_diz_o_nome_dela(monkeypatch):
    calculou, dormiu = [], []
    monkeypatch.setattr(sentido, "vetores", lambda textos, tipo: calculou.append((textos, tipo)))
    monkeypatch.setattr(sentido.time, "sleep", dormiu.append)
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
