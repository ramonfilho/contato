"""A troca do item e o cancelamento do pedido pelos botões da página, num navegador de verdade (contato/tela_da_troca.py, 01/01/2027)."""
from __future__ import annotations

import re

import pytest

from tests.test_cliques_da_compra_no_navegador import Quem
from tests.test_compra_no_navegador import CORTES, site  # noqa: F401 - a fixture do site
from tests.test_espera_no_navegador import navegador  # noqa: F401 - a fixture do navegador

playwright = pytest.importorskip("playwright.sync_api")
ABRIR = "button.primary[value=abrir]"


@pytest.mark.parametrize("largura", [1280, 390])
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
    pg.goto(f"{site.raiz}/compra?processo={numero}")
    pg.get_by_role("link", name="Trocar item").click()
    pg.wait_for_url(re.compile(r"/pedido\?troca="))
    expect(pg.locator("h1")).to_have_text("Trocar o item do pedido")
    expect(pg.locator("#t_1")).to_have_value("zzz cadeira especial")
    expect(pg.locator(ABRIR)).to_have_text("Trocar o item")
    assert pg.locator("tr[data-linha]").count() == 1 and not pg.locator("[data-eliminar], [data-mais-uma]").count() and pg.evaluate(CORTES) == []
    pg.fill("#t_1", "zzz maca especial")
    pg.fill("#n_1", "1.500")
    pg.click("h1")
    expect(pg.locator(ABRIR)).to_have_text("Trocar o item")
    expect(pg.locator(ABRIR)).not_to_have_attribute("aria-disabled", "true")
    pg.click(ABRIR)
    pg.wait_for_url(re.compile(r"/compra\?.*feito=trocou"))
    expect(pg.locator("#conteudo")).to_contain_text("Era 2 unidades de zzz cadeira especial. Agora é 1.500 unidades de zzz maca especial.")
    expect(pg.locator("h1")).to_contain_text("zzz maca especial")
    pg.get_by_role("link", name="Trocar item").click()          # quem volta encontra o item de agora, e não o rascunho de antes
    expect(pg.locator("#t_1")).to_have_value("zzz maca especial")
    pg.get_by_role("link", name="Voltar sem trocar").click()
    pg.wait_for_url(re.compile(r"/compra\?processo="))
    assert not pg.locator("#cancelar").is_visible()          # o cancelamento pergunta antes
    pg.get_by_role("link", name="Cancelar o pedido").click()
    pg.get_by_role("button", name="Não cancelar").click()
    assert not pg.locator("#cancelar").is_visible()
    pg.get_by_role("link", name="Cancelar o pedido").click()
    assert pg.evaluate(CORTES) == []
    pg.get_by_role("button", name="Cancelar este pedido").click()
    pg.wait_for_url(re.compile(r"feito=cancelou"))
    expect(pg.locator("#conteudo")).to_contain_text("Este pedido foi cancelado.")
    assert not pg.get_by_role("link", name="Trocar item").count() and not pg.get_by_role("link", name="Cancelar o pedido").count() and pg.evaluate(CORTES) == []
    pg.goto(site.raiz + "/compras")
    expect(pg.locator("#g-canceladas")).to_have_text("Cancelados (1)")
    assert defeitos == [] and pg.evaluate(CORTES) == []
