"""A lista de compras parecidas que se completa sozinha com as que têm outro nome da coisa, no navegador (27/12/2026): o que está debaixo do mouse não sai do lugar.

Sem o Playwright ou sem o navegador instalado, o arquivo é pulado. Com CONTATO_TESTE_NAVEGADOR=webkit ele roda no motor do Safari."""
from __future__ import annotations

import threading
import time
from urllib.parse import parse_qs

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
    monkeypatch.setattr(parecidas, "TEMPO_DA_PERGUNTA_S", 0.2)      # com o 1,2 s de verdade, nenhuma pergunta caberia no prazo encurtado, e a primeira parte sairia vazia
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
    pg.get_by_role("button", name="Ver mais 2 compras").click()
    playwright.expect(pg.locator(f"{CARTOES}:visible")).to_have_count(3)
    assert pg.evaluate("() => document.documentElement.scrollWidth <= innerWidth")


A_VISTA = """() => [...document.querySelectorAll('button, a, summary, textarea, select, li.compra, li.compra label, li.compra input')].map(e => [e, e.getBoundingClientRect()])
    .filter(([e, r]) => r.height && r.bottom > 0 && r.top < innerHeight && getComputedStyle(e).visibility === 'visible')
    .map(([e, r]) => [e.tagName + ' ' + (e.innerText || e.value || '').slice(0, 30), Math.round(r.left), Math.round(r.top)])"""


# Ao trazer a barra do pé para a tela, o Playwright às vezes rola 258 pontos a mais, e o botão fica debaixo da faixa das etapas antes de a lista se completar. Quem usa a página não mira um botão que
# não vê. Medido em 26 vezes no chromium, em 31/12/2026: a única que caiu já tinha a faixa por cima do botão antes de o mouse se mexer.
DEIXA_O_BOTAO_A_VISTA = """b => { const r = b.getBoundingClientRect(), y = r.top + r.height / 2;
    if (!b.contains(document.elementFromPoint(r.left + r.width / 2, y))) scrollBy({ top: y - innerHeight / 2, behavior: 'instant' }); }"""
NO_BOTAO = "(b, [x, y]) => b.contains(document.elementFromPoint(x, y))"


@pytest.mark.parametrize("rolada", [0, 1], ids=["no alto", "na barra do pé"])
@pytest.mark.parametrize("de_fora", [False, True], ids=["só Contagem", "com outros órgãos"])
def test_com_o_mouse_a_caminho_nada_do_que_esta_na_tela_anda_e_o_clique_vai_no_botao_mirado(lista, compras, monkeypatch, de_fora, rolada):  # noqa: F811
    """A conferência de 28/12/2026: a lista se completava com o mouse a caminho, o botão descia 630 pontos em 390 de largura e 416 em 1280, e o clique trocava a compra marcada."""
    pg = lista.pg
    if de_fora:
        monkeypatch.setenv(parecidas.VARIAVEL_FUNCAO_DE_FORA, "funcao-de-fora")
        lista.outras["de_fora"] = lambda campos: "segura"
    lista.procurar("leite em pó")
    playwright.expect(pg.get_by_text(parecidas.COMPLETANDO)).to_be_visible()
    marcada = pg.locator("#lista input[name=escolha]:checked").get_attribute("value")
    continuar = pg.locator("#lista .acoes button:visible").first
    (pg.locator(".rodape-da-escolha") if rolada else continuar).scroll_into_view_if_needed()
    continuar.evaluate(DEIXA_O_BOTAO_A_VISTA)
    caixa = continuar.bounding_box()
    alvo = (caixa["x"] + caixa["width"] / 2, caixa["y"] + caixa["height"] / 2)
    assert continuar.evaluate(NO_BOTAO, list(alvo)), "o teste mirou um botão coberto"
    antes = pg.evaluate(A_VISTA)
    pg.mouse.move(5, 5)
    pg.mouse.move(alvo[0] - 60, alvo[1] - 90, steps=4)
    lista.chegar()
    playwright.expect(pg.locator(CARTOES)).to_have_count(3)
    pg.mouse.move(*alvo, steps=4)
    depois = pg.evaluate(A_VISTA)
    andou = [(a, d) for a in antes for d in depois if a[0] == d[0] and a[1] == d[1] and abs(a[2] - d[2]) > 1]
    assert [a for a in antes if a not in depois and not any(a[0] == d[0] and abs(a[1] - d[1]) <= 1 and abs(a[2] - d[2]) <= 1 for d in depois)] == [], andou
    assert continuar.evaluate(NO_BOTAO, list(alvo)), "a lista que chegou pôs outra coisa por cima do botão"
    with pg.expect_request(lambda r: r.method == "POST" and "acao=escolher" in (r.post_data or "")) as pedido:
        pg.mouse.click(*alvo)
    assert parse_qs(pedido.value.post_data)["escolha"] == [marcada]


def test_ver_mais_poe_as_novas_no_fim_e_o_clique_duplo_nao_troca_a_marcada(lista):
    pg = lista.pg
    lista.procurar("leite em pó")
    playwright.expect(pg.get_by_text(parecidas.COMPLETANDO)).to_be_visible()
    marcada = pg.locator("#lista input[name=escolha]:checked").get_attribute("value")
    lista.chegar()
    pg.get_by_role("button", name="Ver mais 2 compras").dblclick()
    playwright.expect(pg.locator(f"{CARTOES}:visible")).to_have_count(3)
    assert pg.locator("#lista input[name=escolha]:checked").get_attribute("value") == marcada and pg.get_by_role("button", name="Ver mais 2 compras").count() == 0


def test_sem_a_palavra_digitada_a_pagina_diz_que_procura_os_outros_nomes_e_a_lista_chega_sozinha(lista):
    pg = lista.pg
    lista.site.juiz(None)
    with pg.expect_request(lambda r: "acao=completar" in (r.post_data or "")) as pedido:
        lista.procurar("cappuccino")
    assert 0.5 <= float(parse_qs(pedido.value.post_data)["passou"][0]) < 7      # o prazo do servidor conta desde o clique, e não desde este segundo pedido
    playwright.expect(pg.get_by_text(parecidas.PROCURANDO_OUTRO_NOME)).to_be_visible()
    assert pg.locator(CARTOES).count() == 0 and not lista.esperando
    lista.chegar()
    playwright.expect(pg.locator(CARTOES)).to_have_count(2)      # as duas que têm um dos nomes inteiro no título
    assert pg.get_by_text(parecidas.PROCURANDO_OUTRO_NOME).count() == 0 and pg.evaluate("() => document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.parametrize("quanto", [7, 30, "erro"])
def test_com_a_ia_presa_a_lista_aparece_em_ate_7_segundos_sem_aviso(pagina, processo, compras, monkeypatch, quanto):  # noqa: F811
    """Ramon, 31/12/2026: "Um aviso de tente novamente é inaceitável". Do clique até as 3 mais perto na tela, com a rede e a página juntas: 6,4 s no Mac. A folga é da máquina do GitHub, que demora para abrir a página."""
    from contato import juiz_da_base_de_leitura as juiz
    solta = threading.Event()

    def presa(*_, **__):
        if quanto != "erro":
            solta.wait(quanto)
        raise juiz.ErroDoJuiz("fora do ar")
    for pergunta in ("julgar_candidatas", "dizer_as_iguais", "dizer_as_relacoes"):
        monkeypatch.setattr(tela, pergunta, presa)
    pagina.outras["relacoes"] = lambda campos: "segura"      # as etiquetas vêm depois da lista, noutro pedido, e aqui ele prenderia o navegador do teste
    inicio = time.monotonic()
    pagina.abrir(processo)
    playwright.expect(pagina.pg.locator(f"{CARTOES}:visible")).to_have_count(3, timeout=9000)
    levou = time.monotonic() - inicio
    solta.set()
    dito = pagina.pg.locator("#conteudo").inner_text()
    assert levou < (5 if quanto == "erro" else parecidas.PRAZO_DA_BUSCA_S + 2) and pagina.pg.locator("#lista .recado-da-busca, #lista .br-message.danger").count() == 0
    assert parecidas.CONTINUA_PROCURANDO not in dito and parecidas.PAROU_DE_PROCURAR not in dito and not pagina.erros
