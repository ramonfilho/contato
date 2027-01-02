"""O desenho da página Complete o pedido, num navegador de verdade: o motivo por clique, a entrega, a bolinha sem tamanhos e a faixa do alto (01/01/2027).
O pedido é o de bolinha de tênis de mesa com camiseta. A bolinha não se divide, e a camiseta sim."""
from __future__ import annotations

import re

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_compra_no_navegador import Pessoa, site  # noqa: E402,F401 - a pessoa que usa o sistema e o site inteiro no computador
from tests.test_espera_no_navegador import navegador  # noqa: E402,F401 - a fixture do navegador

ITENS = (("BOLINHA TENIS DE MESA OFICIAL 40 MM TRES ESTRELAS BRANCA PARA CAMPEONATO", "100"), ("camiseta de malha", "40"))
FALTA = "() => { const a = document.querySelector('[data-falta-o-porque]'); return !!a && a.checkVisibility({ visibilityProperty: true }); }"
SOBRA = "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
VAO = "() => { const b = s => document.querySelector(s).getBoundingClientRect(); return b('main h1').top - b('.fita').bottom; }"
SOBRE_O_AVISO = """() => { const a = document.querySelector('.ui-aviso').getBoundingClientRect();
  return [...document.querySelectorAll('main :is(h1,.sub,.fita,input,textarea)')].map(e => [e, e.getBoundingClientRect()])
    .filter(([, r]) => r.width && r.top < a.bottom && r.bottom > a.top && r.left < a.right && r.right > a.left).map(([e]) => e.className || e.tagName); }"""
VAZIOS = """() => { const f = document.querySelector('[data-completar]'), d = f.getBoundingClientRect(), b = [...f.querySelectorAll(':scope>fieldset')].map(e => [e.dataset.assunto, e.getBoundingClientRect()]);
  return b.filter(([, r]) => d.right - r.right > 60 && !b.some(([, o]) => o.left > r.right && Math.abs(o.top - r.top) < 20)).map(([n]) => n); }"""


@pytest.fixture(params=[1385, 390])
def na_pagina(request, navegador, site):  # noqa: F811
    defeitos: list[str] = []
    p = Pessoa(navegador, site, "saude", request.param, defeitos)
    p.idas = []
    p.pg.on("request", lambda r: p.idas.append(r.post_data or "") if r.method == "POST" else None)
    p.clica("Novo pedido", vai="/pedido")
    for n, (texto, quantidade) in enumerate(ITENS, 1):
        p.pg.fill(f"#t_{n}", texto)
        p.pg.fill(f"#n_{n}", quantidade)
    p.pg.press(f"#n_{len(ITENS)}", "Tab")
    for n in range(1, len(ITENS) + 1):
        p.pg.locator(f"[name=i_{n}]").first.wait_for(state="attached")
    p.clica("Abrir pedido", vai=r"/completar\?processo=")
    p.confere("complete o pedido")
    yield p
    assert not defeitos, defeitos


def _liga(p, nome, valor):
    """O clique no nome da opção, como a pessoa faz."""
    campo = p.pg.locator(f"[name={nome}][value={valor}]")
    p.pg.locator(f"label[for={campo.get_attribute('id')}]").click()
    assert campo.is_checked()


def test_o_clique_escreve_a_frase_cala_o_aviso_e_a_pessoa_pode_mudar(na_pagina):
    p = na_pagina
    falta, texto = lambda: p.pg.evaluate(FALTA), p.pg.locator("#motivo")          # noqa: E731
    onde = "() => document.querySelector('#aconteceu-1').getBoundingClientRect().top + scrollY"
    p.pg.wait_for_function("() => !document.getAnimations().some(a => a.playState === 'running' && a.effect.target.tagName === 'MAIN')")          # a página entra com um movimento curto
    altura = p.pg.evaluate(onde)
    assert falta() and p.pg.locator("[name=aconteceu]").count() == 6 and not p.pg.locator("[name=aconteceu]:checked").count() and not texto.is_visible() and not p.pg.locator("#outro").is_visible()
    _liga(p, "aconteceu", "acabou")
    assert not falta() and texto.is_visible() and re.fullmatch(r"A Secretaria Municipal de Saúde precisa repor 100 unidades de bolinha .* e 40 unidades de camiseta de malha, porque o estoque acabou\.", texto.input_value())
    assert p.pg.evaluate(onde) == pytest.approx(altura, abs=0.5), "nada anda debaixo do clique quando o aviso some"
    assert p.pg.evaluate("() => { const t = document.querySelector('#motivo'); return t.scrollHeight - t.clientHeight; }") <= 1, "a frase aparece inteira, e o motivo fica no fim dela"
    _liga(p, "aconteceu", "quebrou")
    assert texto.input_value().endswith("porque o que estava em uso quebrou.") and not p.pg.locator("[data-frase-pronta]").is_visible()
    texto.fill("As bolinhas da escola de esportes racharam.")
    _liga(p, "aconteceu", "nova")
    assert texto.input_value() == "As bolinhas da escola de esportes racharam.", "o que ela escreveu não se troca sozinho"
    p.pg.locator("[data-frase-pronta]").click()
    assert texto.input_value().endswith("para uma atividade nova.")


def test_so_outro_motivo_pede_uma_linha(na_pagina):
    p = na_pagina
    _liga(p, "aconteceu", "outro")
    assert p.pg.evaluate(FALTA) and p.pg.locator("#outro").is_visible() and not p.pg.locator("#motivo").is_visible()
    p.pg.fill("#outro", "ok")
    assert p.pg.evaluate(FALTA), "uma palavra solta não diz o motivo"
    p.pg.fill("#outro", "torneio das escolas em maio")
    assert not p.pg.evaluate(FALTA)
    _liga(p, "aconteceu", "contrato")
    assert not p.pg.evaluate(FALTA) and not p.pg.locator("#outro").is_visible() and p.pg.input_value("#motivo").endswith("porque o contrato atual vence.")


def test_o_intervalo_so_aparece_com_duas_entregas_ou_mais(na_pagina):
    p = na_pagina
    intervalo = p.pg.locator("#cada_dias")
    for partes, aparece in (("1", False), ("2", True), ("12", True), ("", False), ("1", False)):
        p.pg.fill("#partes", partes)
        assert intervalo.is_visible() is aparece and intervalo.is_enabled() is aparece, partes
    prazo, conta = p.pg.locator("#prazo_dias").bounding_box(), p.pg.locator("#prazo_uteis").bounding_box()
    assert abs(prazo["y"] - conta["y"]) < 6 and conta["x"] >= prazo["x"] + prazo["width"], "dias ou dias úteis fica no mesmo campo do prazo"


def test_o_que_saiu_da_pagina_saiu_e_ela_nao_procura_o_preco(na_pagina):
    p = na_pagina
    p.pg.wait_for_timeout(3500)          # a procura de antes ia a cada 3 segundos
    texto = p.pg.inner_text("#conteudo")
    assert not re.search("Prioridade|depende de outro pedido|muda o preço|mudam o preço", texto) and not p.pg.locator("[name=prioridade], [name=vinculo], [name^=medida_]").count()
    assert not [i for i in p.idas if "acao=medidas" in i]
    divididos = p.pg.locator("[data-assunto=variacao]").all_inner_texts()
    assert len(divididos) == 1 and "camiseta" in divididos[0].lower() and "BOLINHA" not in divididos[0].upper()


def test_a_faixa_do_alto_diz_que_ha_outro_item_e_nada_passa_da_tela(na_pagina):
    p = na_pagina
    nome = p.pg.locator(".fita .nome").inner_text()
    assert "BOLINHA" in nome and nome.endswith("… e mais 1")
    assert p.pg.evaluate(SOBRA) <= 0 and p.pg.evaluate(VAZIOS) == [], "nenhuma caixa fica sozinha na linha com um vazio do lado"
    aviso = p.pg.locator(".lugar-do-aviso .ui-aviso")
    p.pg.wait_for_function("() => !document.getAnimations().some(a => a.playState === 'running' && a.effect.target.closest('main'))")          # o aviso entra com um movimento curto
    assert aviso.is_visible() and p.pg.evaluate(SOBRE_O_AVISO) == []
    assert 0 <= p.pg.evaluate(VAO) <= (30 if p.largura > 760 else 90), "com o aviso aberto, o título já vem logo depois das 9 etapas"
    aviso.locator("button").click()
    aviso.wait_for(state="detached")
    assert 0 <= p.pg.evaluate(VAO) <= 30


def test_o_que_ela_confirmou_vai_ao_documento_e_volta_igual(na_pagina):
    p = na_pagina
    endereco = p.pg.url.split("&")[0]
    _liga(p, "aconteceu", "contrato")
    p.pg.fill("#endereco", "Rua Dois, 225, Centro")
    p.pg.fill("#partes", "3")
    p.pg.select_option("#cada_dias", "30")
    p.pg.fill("#prazo_dias", "10")
    p.pg.select_option("#prazo_uteis", "1")
    if not p.pg.locator("[name=dotacao][value^='1']:checked").count():
        p.pg.get_by_label("É registro de preços", exact=False).check()
    _liga(p, "plano", "sim")
    p.pg.locator("button[name=acao][value=confirmar]:visible").first.click()
    p.pg.wait_for_url(re.compile(r"/compra\?processo="))
    p.pg.goto(endereco.replace("/completar", "/documento") + "&tipo=pedido")
    papel = p.pg.inner_text("#conteudo")
    assert "40 unidades de camiseta de malha, porque o contrato atual vence." in papel and "FALTA: o que aconteceu" not in papel and "10 dias úteis" in papel and "prioridade" not in papel.lower()
    p.pg.goto(endereco)
    assert p.pg.locator("[name=aconteceu][value=contrato]").is_checked() and p.pg.input_value("#motivo").endswith("porque o contrato atual vence.")
    assert (p.pg.input_value("#partes"), p.pg.input_value("#cada_dias"), p.pg.input_value("#prazo_uteis")) == ("3", "30", "1") and not p.pg.evaluate(FALTA)
