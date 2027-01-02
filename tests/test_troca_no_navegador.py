"""O Editar pedido, que troca o item, e o cancelamento do pedido pelos botões da página do pedido, num navegador de verdade (contato/tela_da_troca.py, 01/01/2027, com o desenho de 02/01/2027)."""
from __future__ import annotations

import re

import pytest

from contato import tela_visual as visual
from tests import test_compra_em_andamento as em_andamento
from tests.site_da_compra_apoio import CHAVE
from tests.test_cliques_da_compra_no_navegador import Quem
from tests.test_compra_no_navegador import CORTES, site  # noqa: F401 - a fixture do site
from tests.test_espera_no_navegador import navegador  # noqa: F401 - a fixture do navegador

playwright = pytest.importorskip("playwright.sync_api")
ABRIR, EDITAR, TROCOU = "button.primary[value=abrir]", "Editar pedido", re.compile(r"/completar\?.*feito=trocou")


@pytest.mark.parametrize("largura", [1385, 390])
def test_a_secretaria_troca_o_item_confere_o_que_mudou_e_cancela(navegador, site, largura):  # noqa: F811
    defeitos: list[str] = []
    eu = Quem(navegador, site, "saude", largura, defeitos)
    pg, expect = eu.pg, playwright.expect
    pg.goto(site.raiz + "/pedido")
    pg.fill("#t_1", "zzz cadeira especial")
    pg.fill("#n_1", "2")
    pg.click("h1")
    expect(pg.locator(ABRIR)).to_have_text("Abrir pedido")
    pg.click(ABRIR)
    pg.wait_for_url(re.compile(r"/completar\?"))
    numero = re.search(r"processo=(\d+)", pg.url)[1]
    pg.get_by_role("link", name=EDITAR, exact=True).click()
    pg.wait_for_url(re.compile(r"/pedido\?troca="))
    expect(pg.locator("h1")).to_have_text(EDITAR)
    expect(pg.locator("#t_1")).to_have_value("zzz cadeira especial")
    expect(pg.locator(ABRIR)).to_have_text(visual.TROCAR)
    assert pg.locator("tr[data-linha]").count() == 1 and pg.locator("[data-eliminar]").is_visible() and pg.locator("[data-mais-uma]").is_visible() and pg.evaluate(CORTES) == []
    pg.fill("#t_1", "zzz maca especial")
    pg.fill("#n_1", "1.500")
    pg.click("h1")
    expect(pg.locator(ABRIR)).to_have_text(visual.TROCAR)
    expect(pg.locator(ABRIR)).not_to_have_attribute("aria-disabled", "true")
    pg.click(ABRIR)
    pg.wait_for_url(TROCOU)
    expect(pg.locator("#conteudo")).to_contain_text("Era 2 unidades de zzz cadeira especial. Agora é 1.500 unidades de zzz maca especial.")
    expect(pg.locator(".fita a.nome")).to_contain_text("zzz maca especial")
    pg.get_by_role("link", name=EDITAR, exact=True).click()          # quem volta encontra o item de agora, e não o rascunho de antes
    expect(pg.locator("#t_1")).to_have_value("zzz maca especial")
    pg.get_by_role("link", name="Voltar sem mudar").click()
    pg.wait_for_url(re.compile(r"/completar\?processo="))
    assert not pg.locator("#cancelar").is_visible()          # o cancelamento pergunta antes
    pg.get_by_role("link", name="Cancelar o pedido").click()
    pg.get_by_role("button", name="Não cancelar").click()
    assert not pg.locator("#cancelar").is_visible()
    pg.get_by_role("link", name="Cancelar o pedido").click()
    assert pg.evaluate(CORTES) == []
    pg.get_by_role("button", name="Cancelar este pedido").click()
    pg.wait_for_url(re.compile(r"feito=cancelou"))
    expect(pg.locator("#conteudo")).to_contain_text("Este pedido foi cancelado.")
    pg.goto(f"{site.raiz}/completar?processo={numero}")          # a página do pedido não abre mais, e leva à da compra
    pg.wait_for_url(re.compile(r"/compra\?processo="))
    assert not pg.get_by_role("link", name=EDITAR).count() and not pg.get_by_role("link", name="Cancelar o pedido").count() and pg.evaluate(CORTES) == []
    pg.goto(site.raiz + "/compras")
    expect(pg.locator("#g-canceladas")).to_have_text("Cancelados (1)")
    assert defeitos == [] and pg.evaluate(CORTES) == []


@pytest.mark.parametrize("largura", [1385, 390])
def test_com_o_estudo_escrito_ela_troca_e_depois_de_aprovado_so_quem_abriu_cancela(navegador, site, largura, monkeypatch):  # noqa: F811
    monkeypatch.setattr(em_andamento, "chamar", lambda op, **campos: {"ok": True, "resultado": site.chamar(op, campos)})
    saude, central = (em_andamento.certo("acesso.entrar", email=f"{nome}@teste.invalid", chave=CHAVE)["usuario"]["id"] for nome in ("saude", "central"))
    numero, defeitos, expect = em_andamento.abrir(saude), [], playwright.expect
    em_andamento.escolher(saude, numero)
    em_andamento.escrever(saude, numero, "estudo_tecnico")
    ela, outra = (Quem(navegador, site, nome, largura, defeitos).pg for nome in ("saude", "central"))
    compra, pedido = f"{site.raiz}/compra?processo={numero}", f"{site.raiz}/completar?processo={numero}"

    ela.goto(pedido)
    ela.get_by_role("link", name=EDITAR, exact=True).click()
    expect(ela.locator("#conteudo")).to_contain_text("O estudo técnico que já está escrito sai da compra")
    assert ela.evaluate(CORTES) == []
    ela.fill("#t_1", "zzz maca especial")
    ela.click("h1")
    expect(ela.locator(ABRIR)).to_have_text(visual.TROCAR)
    expect(ela.locator(ABRIR)).not_to_have_attribute("aria-disabled", "true")
    ela.click(ABRIR)
    ela.wait_for_url(TROCOU)
    expect(ela.locator("#conteudo")).to_contain_text("O estudo técnico que estava escrito sai da compra")
    assert ela.evaluate(CORTES) == []

    em_andamento.ate(saude, central, numero, "pesquisa-de-precos")          # o estudo do item novo é escrito e aprovado
    for pg in (ela, outra):
        pg.goto(pedido)
        assert not pg.get_by_role("link", name=EDITAR).count() and pg.evaluate(CORTES) == []
    expect(ela.locator("#conteudo")).to_contain_text("O estudo técnico já foi aprovado, e o item não muda mais. Para comprar outro item, cancele este pedido e faça outro.")
    assert not outra.get_by_role("link", name="Cancelar o pedido").count() and not outra.locator("#cancelar").count()
    ela.goto(f"{site.raiz}/pedido?troca={numero}")          # o endereço guardado de antes volta para a compra
    ela.wait_for_url(re.compile(r"/compra\?processo="))
    ela.goto(pedido)
    ela.get_by_role("link", name="Cancelar o pedido").click()
    ela.get_by_role("button", name="Cancelar este pedido").click()
    ela.wait_for_url(re.compile(r"feito=cancelou"))
    outra.goto(compra)
    for pg in (ela, outra):
        expect(pg.locator("#conteudo")).to_contain_text("Este pedido foi cancelado.")
        assert pg.evaluate(CORTES) == []
    assert defeitos == []


@pytest.mark.parametrize("largura", [1385, 390])
def test_o_que_ela_escreveu_e_nao_confirmou_continua_la_depois_da_troca(navegador, site, largura, monkeypatch):  # noqa: F811
    monkeypatch.setattr(em_andamento, "chamar", lambda op, **campos: {"ok": True, "resultado": site.chamar(op, campos)})
    saude = em_andamento.certo("acesso.entrar", email="saude@teste.invalid", chave=CHAVE)["usuario"]["id"]
    numero, defeitos, expect = em_andamento.abrir(saude), [], playwright.expect
    pg, completar = Quem(navegador, site, "saude", largura, defeitos).pg, f"{site.raiz}/completar?processo={numero}"
    escritos = {"#motivo": "A cadeira de rodas do posto quebrou ontem.", "#endereco": "Rua Nova, 45"}
    pg.goto(completar)
    with pg.expect_response(lambda r: r.request.method == "POST" and "acao=rascunho" in (r.request.post_data or "") and "Rua+Nova" in (r.request.post_data or "")):          # a página grava sozinha
        pg.locator("label[for=aconteceu-1]").click()          # o clique escreve a frase pronta, e ela põe a dela no lugar
        for campo, texto in escritos.items():
            pg.fill(campo, texto)
        pg.click("h1")
    pg.get_by_role("link", name=EDITAR, exact=True).click()
    pg.fill("#t_1", "zzz maca especial")
    pg.click("h1")
    expect(pg.locator(ABRIR)).to_have_text(visual.TROCAR)
    expect(pg.locator(ABRIR)).not_to_have_attribute("aria-disabled", "true")
    pg.click(ABRIR)
    pg.wait_for_url(TROCOU)
    expect(pg.locator("#conteudo")).to_contain_text("O que você escreveu está de volta, e ainda não foi confirmado.")
    for _ in range(2):
        pg.goto(completar)
        for campo, texto in escritos.items():
            expect(pg.locator(campo)).to_have_value(texto)
        expect(pg.locator("[data-confira-o-texto=motivo]")).to_be_visible()
        expect(pg.locator("[data-confira-o-texto=motivo]")).to_contain_text("O pedido mudou. Confira se este texto ainda está certo.")
        expect(pg.locator("[data-item-novo]")).to_contain_text("responda de novo ao plano anual")
        assert pg.evaluate(CORTES) == []
    assert defeitos == []
