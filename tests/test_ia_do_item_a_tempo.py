"""A escolha do item do pedido pelo modelo responde dentro dos 3 segundos (01/01/2027): o que vem antes da pergunta fica pronto, o banco tem limite, e a resposta atrasada fica guardada."""
import time

import pytest

from contato import juiz_da_base_de_leitura as juiz
from contato import nuvem, tela_do_piloto as tela
from tests.test_item_ja_escolhido import _linha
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


def test_a_conexao_se_abre_enquanto_o_banco_separa_os_finalistas(con, fonte, na_nuvem, monkeypatch):  # noqa: F811
    abertas_antes_da_pergunta = []

    def escolher(texto, finalistas, chave, **_):
        itens = finalistas([])
        abertas_antes_da_pergunta.append(_espera(lambda: na_nuvem["conexoes"]))
        return {"itens": itens, "por": "escolha", "custo": 0.0, "a_vista": []}
    monkeypatch.setattr(escolha_do_item, "escolher", escolher)
    assert _linha(fonte, "saude", "escolher", "papel sulfite")["statusCode"] == 200
    assert abertas_antes_da_pergunta == [[(juiz.HOST, 1)]]
