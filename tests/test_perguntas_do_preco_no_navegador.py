"""As três perguntas do preço chegam depois de a página abrir e não empurram o botão que está debaixo do mouse (27/12/2026). Roda no motor do Safari e no do Chrome, com o compra.js de verdade."""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")
from contato import tela_do_complemento  # noqa: E402
from tests import medidas_de_mentira  # noqa: E402
from tests.test_espera_no_navegador import navegador  # noqa: E402,F401 - a fixture do navegador

PAGINA = """<!doctype html><meta charset="utf-8"><title>x</title><form data-completar data-medidas method="post" action="/completar"><input type="hidden" name="token" value="t">
<input type="hidden" name="processo" value="1"><fieldset data-assunto="dotacao" style="height:200px"><legend>Dotação</legend></fieldset><p data-estado></p>
<div class="acoes"><button type="submit">Confirmar e seguir</button></div></form><script src="/compra.js"></script>"""


def test_as_perguntas_esperam_o_mouse_sair_do_botao(navegador):  # noqa: F811
    p, pedidos = navegador.new_page(viewport={"width": 1280, "height": 800}), []
    bloco = tela_do_complemento.bloco_do_preco({"prontas": True, "perguntas": medidas_de_mentira.perguntas(medidas_de_mentira.PESQUISA)})

    def responde(rota):
        if rota.request.method == "POST":
            pedidos.append(rota.request.post_data)
            return rota.fulfill(status=202, body="") if len(pedidos) == 1 else rota.fulfill(status=200, content_type="text/html; charset=utf-8", body=bloco)
        if rota.request.url.endswith("compra.js"):
            return rota.fulfill(content_type="text/javascript; charset=utf-8", body=(Path(tela_do_complemento.__file__).parent / "tela_estatica" / "compra.js").read_text(encoding="utf-8"))
        return rota.fulfill(content_type="text/html; charset=utf-8", body=PAGINA)
    p.route("**/*", responde)
    p.goto("http://prova.invalid/completar")
    p.hover("button")
    antes = p.locator("button").bounding_box()["y"]
    for _ in range(80):
        if len(pedidos) >= 2:
            break
        p.wait_for_timeout(100)
    p.wait_for_timeout(700)
    assert len(pedidos) == 2 and "acao=medidas" in pedidos[0]                              # a que respondeu 202 é perguntada de novo
    assert p.locator("[data-assunto=preco]").count() == 0 and p.locator("button").bounding_box()["y"] == antes
    p.mouse.move(400, 60)
    p.wait_for_selector("[data-assunto=preco]", timeout=5000)
    assert p.locator("[data-assunto=preco] input").count() == 3 and p.input_value("#medida_i1_visitas_por_mes") == "1 visita"
