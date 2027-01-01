"""A escolha do item do pedido pelo modelo responde dentro dos 3 segundos (01/01/2027): o que vem antes da pergunta fica pronto, o banco tem limite, e a resposta atrasada fica guardada."""
import time

import pytest

from contato import juiz_da_base_de_leitura as juiz
from contato import nuvem, tela_do_piloto as tela
from tests.test_pedido_pelo_catalogo import con, fonte, sessao_de, tratar  # noqa: F401



@pytest.fixture
def na_nuvem(monkeypatch):
    """Como na função da nuvem, sem rede nenhuma. Devolve {"chave": quantas leituras, "conexoes": quantas de cada vez}."""
    feitas = {"chave": 0, "conexoes": []}
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "/contato/teste/chave")
    monkeypatch.setattr(nuvem, "na_lambda", lambda: True)
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda nome, **_: feitas.update(chave=feitas["chave"] + 1) or "chave")
    monkeypatch.setattr(nuvem, "abrir_antes", lambda host, quantas: feitas["conexoes"].append((host, quantas)))
    return feitas


def _espera(pronto, ate_s=3.0):
    fim = time.monotonic() + ate_s
    while not pronto() and time.monotonic() < fim:
        time.sleep(0.01)
    return pronto()


def test_a_pagina_do_pedido_ja_abre_a_conexao_com_o_modelo(con, fonte, na_nuvem):  # noqa: F811
    assert tratar(fonte, "/pedido", sessao=sessao_de(fonte, "saude"))["statusCode"] == 200
    assert _espera(lambda: na_nuvem["conexoes"]) == [(juiz.HOST, 1)]
