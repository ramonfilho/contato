"""A lista de compras parecidas que se completa sozinha com as que têm outro nome da coisa, no navegador (27/12/2026): o que está debaixo do mouse não sai do lugar.

Sem o Playwright ou sem o navegador instalado, o arquivo é pulado. Com CONTATO_TESTE_NAVEGADOR=webkit ele roda no motor do Safari."""
from __future__ import annotations

import threading

import pytest

playwright = pytest.importorskip("playwright.sync_api")

from contato import tela_compras_parecidas as parecidas, tela_do_piloto as tela  # noqa: E402
from tests.test_compras_para_escolher import compras, con, processo, site, usuarios  # noqa: E402,F401
from tests.test_espera_no_navegador import navegador, pagina  # noqa: E402,F401

CARTOES = "#lista ol.compras-parecidas li.compra"
DEBAIXO_DO_MOUSE = """() => { const e = [...document.querySelectorAll('button, a, summary, li.compra')].filter(e => e.matches(':hover')).pop();
                              return e && [e.innerText.slice(0, 40), Math.round(e.getBoundingClientRect().top)]; }"""


@pytest.fixture(params=[(390, 844), (1280, 800)], ids=["390", "1280"])
def lista(request, pagina, processo, monkeypatch):  # noqa: F811
    """A página aberta, com o modelo que só diz os outros nomes da coisa quando o teste manda (`chegar`)."""
    chegaram, ditos = threading.Event(), {"nomes": ["café torrado", "café solúvel"], "comum": None, "custo_usd": 0.0}

    def nomes(espera=False):
        if espera and not chegaram.is_set():
            chegaram.wait(20)
            raise tela.FonteIndisponivel("a primeira parte da lista já saiu")      # na nuvem esse pedido já acabou, e aqui ele usaria a mesma conexão do seguinte
        return ditos if chegaram.is_set() else None
    nomes.prontos = chegaram.is_set
    monkeypatch.setattr(tela, "adiantar_os_nomes", lambda objeto, fonte=None: nomes)
    monkeypatch.setattr(parecidas, "PRAZO_DA_LISTA_S", 1.0)
    pagina.outras["completar"] = lambda campos: "segura"

    def chegar():
        chegaram.set()
        pagina.entregar(pagina.presas[-1])
    pagina.chegar = chegar
    pagina.pg.set_viewport_size({"width": request.param[0], "height": request.param[1]})
    pagina.abrir(processo)
    yield pagina
    chegaram.set()


@pytest.mark.parametrize("onde", ["no cartão", "abaixo da lista"])
def test_as_de_outro_nome_entram_no_fim_e_o_que_esta_debaixo_do_mouse_nao_anda(lista, compras, onde):  # noqa: F811
    pg = lista.pg
    lista.procurar("leite em pó")
    playwright.expect(pg.locator(CARTOES)).to_have_count(1)
    playwright.expect(pg.get_by_text(parecidas.COMPLETANDO)).to_be_visible()
    alvo = pg.locator(f"{CARTOES} summary, {CARTOES} button").first if onde == "no cartão" else pg.locator("#lista button:visible").last
    alvo.scroll_into_view_if_needed()
    alvo.hover()
    antes, primeira = pg.evaluate(DEBAIXO_DO_MOUSE), pg.locator(CARTOES).first.inner_text()
    assert antes and (antes[0] in primeira) == (onde == "no cartão"), antes
    lista.chegar()
    playwright.expect(pg.locator(CARTOES)).to_have_count(3)
    depois = pg.evaluate(DEBAIXO_DO_MOUSE)
    assert depois[0] == antes[0] and abs(depois[1] - antes[1]) <= 1, (antes, depois)
    assert pg.locator(CARTOES).first.inner_text() == primeira and pg.get_by_text(parecidas.COMPLETANDO).count() == 0
    assert pg.evaluate("() => document.documentElement.scrollWidth <= innerWidth")


def test_sem_a_palavra_digitada_a_pagina_diz_que_procura_os_outros_nomes_e_a_lista_chega_sozinha(lista):
    pg = lista.pg
    lista.site.juiz(None)
    lista.procurar("cappuccino")
    playwright.expect(pg.get_by_text(parecidas.PROCURANDO_OUTRO_NOME)).to_be_visible()
    assert pg.locator(CARTOES).count() == 0 and not lista.esperando
    lista.chegar()
    playwright.expect(pg.locator(CARTOES)).to_have_count(2)      # as duas que têm um dos nomes inteiro no título
    assert pg.get_by_text(parecidas.PROCURANDO_OUTRO_NOME).count() == 0 and pg.evaluate("() => document.documentElement.scrollWidth <= innerWidth")
