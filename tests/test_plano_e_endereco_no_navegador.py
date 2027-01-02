"""O item do plano anual que aparece na resposta, e a página do pedido depois dos preços, em que só o endereço e o motivo mudam, num navegador de verdade (01/01/2027)."""
from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")

from contato import complemento_do_pedido, db, demanda_no_plano, tela_do_complemento  # noqa: E402
from contato.lambdas import compras_banco  # noqa: E402
from tests.test_complemento_pela_tela import HOJE, semear_plano  # noqa: E402
from tests.test_complete_o_pedido_no_navegador import SOBRA, _liga, _o_papel, _preenche_o_resto, na_pagina  # noqa: E402,F401 - a página Complete o pedido já aberta, com a pessoa da Saúde
from tests.test_compra_no_navegador import site  # noqa: E402,F401
from tests.test_espera_no_navegador import navegador  # noqa: E402,F401

ANO = HOJE.year


@pytest.fixture
def com_o_plano(na_pagina, site, monkeypatch):  # noqa: F811
    """As duas linhas da Saúde de semear_plano, uma delas com a palavra do pedido: a demanda 12 é o item 7, e o item 8 é só um lugar possível."""
    monkeypatch.setattr(complemento_do_pedido, "ano_da_compra", lambda _hoje: ANO)
    monkeypatch.setattr(demanda_no_plano, "mapa", lambda: {"p": {f"12/{ANO}": [[7, 12000.0]]}})
    con = db.conectar("compras", site.url, pasta_migracoes=compras_banco.PASTA)
    semear_plano(con)
    with db.escrever(con):
        con.execute("UPDATE item_do_plano_anual SET classe_nome = 'CAMISETA E OUTROS UNIFORMES' WHERE numero_item = 8")
    con.close()
    na_pagina.pg.reload()
    return na_pagina


def test_a_demanda_digitada_acha_o_item_sem_sair_do_campo(com_o_plano):
    p = com_o_plano.pg
    pergunta, marcado = p.locator("#pergunta-do-plano"), p.locator("[name=plano]:checked")
    assert p.get_by_text("Sim, no item 8: “CAMISETA E OUTROS UNIFORMES”. Valor previsto: R$ 18.000,00.").is_visible() and marcado.count() == 0
    p.locator("#demanda").press_sequentially("12", delay=40)
    p.locator("#pergunta-do-plano", has_text=f"Está no plano anual de {ANO}, no item 7?").wait_for()
    assert marcado.input_value() == "sim" and p.get_by_text("“GRUPO”. Valor previsto: R$ 12.000,00.").is_visible()
    assert p.evaluate("() => document.activeElement.id") == "demanda" and p.input_value("#demanda") == "12" and p.evaluate(SOBRA) <= 0
    p.fill("#demanda", "999")
    p.get_by_text(f"Não encontramos a demanda 999/{ANO} no plano da sua secretaria.").wait_for()
    assert pergunta.inner_text() == "A compra está no plano anual de contratações?" and p.evaluate(SOBRA) <= 0


def test_o_lugar_possivel_que_ela_escolhe_vai_ao_papel(com_o_plano):
    p = com_o_plano.pg
    endereco = p.url.split("&")[0]
    _liga(com_o_plano, "aconteceu", "contrato")
    _preenche_o_resto(com_o_plano)
    p.get_by_text("Sim, no item 8:").click()
    com_o_plano.clica("Avançar para a próxima etapa", vai=r"/compra\?processo=")
    p.goto(endereco)
    assert f"no plano anual de contratações de {ANO}, no item 8: “CAMISETA E OUTROS UNIFORMES”" in _o_papel(com_o_plano)


def test_depois_dos_precos_a_pagina_so_tem_os_dois_e_o_clique_escreve_a_frase(na_pagina, monkeypatch):  # noqa: F811
    p = na_pagina.pg
    endereco = p.url.split("&")[0]
    _liga(na_pagina, "aconteceu", "contrato")
    _liga(na_pagina, "plano", "sim")
    _preenche_o_resto(na_pagina)
    na_pagina.clica("Avançar para a próxima etapa", vai=r"/compra\?processo=")
    for onde in (complemento_do_pedido, tela_do_complemento):
        monkeypatch.setattr(onde, "ainda_muda", lambda _etapa: False)
    na_pagina.idas.clear()
    p.goto(endereco)
    p.locator("h1", has_text="Documento do pedido").wait_for()
    assert p.locator("[data-completar] [name=partes], [data-completar] [name=data], [data-completar] [name=plano]").count() == 0 and p.evaluate(SOBRA) <= 0
    _liga(na_pagina, "aconteceu", "acabou")
    assert p.input_value("#motivo").endswith("porque o estoque acabou.")
    p.fill("#endereco", "Avenida das Flores, 900, Centro")
    na_pagina.confere("endereco e motivo")
    p.wait_for_timeout(2600)
    rascunhos = [i for i in na_pagina.idas if "acao=rascunho" in i and "Flores" in i]
    assert rascunhos and all("formulario=endereco-e-motivo" in i for i in rascunhos), "o que ela escreve fica só no rascunho deste formulário, e quem grava é o botão"
    # a compra deste teste ainda não tem estudo, e o caminho dele leva de volta à página da compra
    na_pagina.defeitos[:] = [d for d in na_pagina.defeitos if not d.endswith("tipo=estudo_tecnico&de=completar respondeu 303")]
    na_pagina.clica("Continuar a compra", vai=r"/compra\?processo=")
    completa = p.inner_text("#completa")
    assert "Avenida das Flores, 900, Centro" in completa and "porque o estoque acabou." in completa
    p.get_by_text("Endereço e motivo guardados.").first.wait_for()          # por último, para o resto ficar provado
